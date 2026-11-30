#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
default_image_repository=deepclaw
compose_files=(--project-directory "$repo_dir"
  -f "$repo_dir/deploy/docker-compose.app.yml"
  -f "$repo_dir/deploy/docker-compose.middleware.yml")

usage() {
  cat <<'EOF'
用法
  bash deploy.sh build TAG [IMAGE_REPOSITORY]   构建后端镜像
  bash deploy.sh publish TAG IMAGE_REPOSITORY   构建并推送后端镜像
  bash deploy.sh dev deploy [app|backend] [TAG]  部署应用，省略 TAG 自动构建
  bash deploy.sh dev deploy [middleware|rustfs|postgres|gateway]  部署基础服务
  bash deploy.sh dev restart [backend|rustfs|postgres|gateway]
  bash deploy.sh dev ps|logs|down
  bash deploy.sh save [app|middleware|rustfs|postgres|gateway] TAG [IMAGE_REPOSITORY]
  bash deploy.sh dev save [app|middleware|rustfs|postgres|gateway] TAG [IMAGE_REPOSITORY]
  bash deploy.sh ENV deploy [app|middleware|rustfs|postgres|gateway] [TAG]
  bash deploy.sh ENV deploy-local [app|backend] TAG [IMAGE_REPOSITORY]
  bash deploy.sh ENV ps|logs|db-check|restart|down

IMAGE_REPOSITORY 示例为 registry.example.com/deepclaw。
app 表示后端应用，前端静态资源随后端镜像发布。
save 省略范围时打包后端、RustFS、PostgreSQL 和 OpenResty。
部署包可直接在离线主机执行 bash deploy.sh ENV deploy。
EOF
}

require_tag() {
  if [[ -z "${1:-}" || ! "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ || "${1,,}" == latest ]]; then
    echo "请指定明确的发布版本，例如 1.0.0。" >&2
    exit 2
  fi
}

compose() {
  docker compose --env-file "$release_file" "${compose_files[@]}" "$@"
}

acquire_deploy_lock() {
  local lock_file="${XDG_RUNTIME_DIR:-/tmp}/deepclaw-release.lock"
  exec 9>"$lock_file"
  if ! flock -n 9; then
    echo "已有部署操作正在执行。" >&2
    exit 1
  fi
}

ensure_application_network() {
  if ! docker network inspect deepclaw >/dev/null 2>&1; then
    docker network create deepclaw >/dev/null
  fi
}

ensure_postgres_volume() {
  local volume="${POSTGRES_DATA_VOLUME:-}"
  if [[ -z "$volume" ]]; then
    volume="$(sed -n 's/^POSTGRES_DATA_VOLUME=//p' "$release_file" | tail -n1)"
  fi
  volume="${volume:-deepclaw-local-postgres-data}"
  if ! docker volume inspect "$volume" >/dev/null 2>&1; then
    docker volume create "$volume" >/dev/null
  fi
}

prepare_image() {
  local image="$1"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker pull "$image"
  fi
}

postgres_compose_args() {
  printf '%s\n' -p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres
}

deploy_rustfs() {
  local source="$1" image
  image="$(compose config --images rustfs)"
  if [[ "$source" == local ]]; then
    docker image inspect "$image" >/dev/null
  else
    prepare_image "$image"
  fi
  ensure_application_network
  compose up -d --pull never --no-build --wait --wait-timeout 180 rustfs
}

deploy_postgres() {
  local source="$1" image
  mapfile -t postgres_args < <(postgres_compose_args)
  image="$(compose "${postgres_args[@]}" config --images postgres)"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    if [[ "$source" == local ]]; then
      echo "本地缺少 PostgreSQL 镜像 $image。" >&2
      return 1
    fi
    compose "${postgres_args[@]}" build postgres
  fi
  ensure_application_network
  ensure_postgres_volume
  compose "${postgres_args[@]}" up -d --pull never --no-build --wait --wait-timeout 180 postgres
}

require_backend() {
  local container health
  container="$(compose ps --status running -q backend)"
  health=""
  if [[ -n "$container" ]]; then
    health="$(docker inspect --format '{{.State.Health.Status}}' "$container")"
  fi
  if [[ "$health" != healthy ]]; then
    echo "当前环境的后端未就绪，请先部署 app 或 backend。" >&2
    return 1
  fi
}

require_rustfs() {
  local container
  container="$(compose ps --status running -q rustfs)"
  if [[ -z "$container" ]] || [[ "$(docker inspect --format '{{.State.Health.Status}}' "$container")" != healthy ]]; then
    echo "当前环境的 RustFS 未就绪，请先部署 rustfs 或 middleware。" >&2
    return 1
  fi
}

deploy_gateway() {
  local source="$1" image
  require_backend
  image="$(compose --profile gateway config --images gateway)"
  if [[ "$source" == local ]]; then
    docker image inspect "$image" >/dev/null
  else
    prepare_image "$image"
  fi
  ensure_application_network
  compose --profile gateway up -d --pull never --no-build --wait --wait-timeout 90 gateway
}

deploy_middleware() {
  local source="$1"
  ensure_application_network
  ensure_postgres_volume
  deploy_rustfs "$source"
  deploy_postgres "$source"
  require_backend
  deploy_gateway "$source"
}

build_backend_image() {
  if [[ ! -f "$repo_dir/frontend/out/index.html" ]]; then
    echo "请先在 frontend 目录执行 pnpm build，生成 frontend/out。" >&2
    exit 2
  fi
  docker build -t "$backend_tag" "$repo_dir"
}

set_image_tag() {
  local version="$1" repository="${2:-$default_image_repository}"
  require_tag "$version"
  backend_tag="${repository%/}/backend:$version"
}

pin_image() {
  local image="$1" digest
  digest="$(docker buildx imagetools inspect "$image" --format '{{.Manifest.Digest}}')"
  if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "无法解析镜像摘要 $image" >&2
    return 1
  fi
  printf '%s@%s\n' "${image%:*}" "$digest"
}

deploy_release() {
  local scope="$1" source="$2" image
  image="$(compose config --images backend)"
  if [[ "$source" == local ]]; then
    docker image inspect "$image" >/dev/null
  else
    [[ "$image" =~ @sha256:[0-9a-f]{64}$ ]] || { echo "发布镜像必须使用 sha256 摘要。" >&2; exit 2; }
    compose pull backend
  fi
  if [[ "$scope" == all ]]; then
    deploy_rustfs online
    deploy_postgres online
  else
    require_rustfs
  fi
  if ! compose run --rm --no-deps --pull never migrate; then
    echo "数据库迁移失败，发布已停止。" >&2
    exit 1
  fi
  compose up -d --pull never --no-build --no-deps --wait --wait-timeout 180 backend
  if [[ "$scope" == all ]]; then
    require_backend
    deploy_gateway online
  fi
}

package_scope_from_manifest() {
  local -n images_ref="$1"
  if [[ -n "${images_ref[backend]:-}" ]]; then
    if [[ -n "${images_ref[rustfs]:-}" && -n "${images_ref[postgres]:-}" && -n "${images_ref[openresty]:-}" ]]; then
      printf '%s\n' all
    else
      printf '%s\n' app
    fi
    return
  fi
  if [[ -n "${images_ref[rustfs]:-}" && -n "${images_ref[postgres]:-}" && -n "${images_ref[openresty]:-}" ]]; then
    printf '%s\n' middleware
  elif [[ -n "${images_ref[rustfs]:-}" ]]; then
    printf '%s\n' rustfs
  elif [[ -n "${images_ref[postgres]:-}" ]]; then
    printf '%s\n' postgres
  elif [[ -n "${images_ref[openresty]:-}" ]]; then
    printf '%s\n' gateway
  else
    printf '%s\n' unknown
  fi
}

env_from_scope() {
  case "$1" in
    backend|app) echo backend ;;
    gateway) echo openresty ;;
    *) echo "$1" ;;
  esac
}

save_package() {
  local scope="$1" version="$2" repository="${3:-$default_image_repository}" name image tag
  require_tag "$version"
  release_file="$repo_dir/deploy/environments/dev/config.env"
  name="deepclaw-$version"
  [[ "$scope" == all ]] || name="deepclaw-$scope-$version"
  packaged_images=()
  if [[ "$scope" == all || "$scope" == app ]]; then
    set_image_tag "$version" "$repository"
    docker image inspect "$backend_tag" >/dev/null
    packaged_images+=("$backend_tag")
  fi
  if [[ "$scope" == all || "$scope" == middleware || "$scope" == rustfs ]]; then
    image="$(compose config --images rustfs)"
    prepare_image "$image"
    tag="$default_image_repository/rustfs:$version"
    docker image tag "$image" "$tag"
    packaged_images+=("$tag")
  fi
  if [[ "$scope" == all || "$scope" == middleware || "$scope" == postgres ]]; then
    image="$(compose --profile postgres config --images postgres)"
    docker image inspect "$image" >/dev/null 2>&1 || compose --profile postgres build postgres
    tag="$default_image_repository/postgres:$version"
    docker image tag "$image" "$tag"
    packaged_images+=("$tag")
  fi
  if [[ "$scope" == all || "$scope" == middleware || "$scope" == gateway ]]; then
    image="$(compose --profile gateway config --images gateway)"
    prepare_image "$image"
    tag="$default_image_repository/openresty:$version"
    docker image tag "$image" "$tag"
    packaged_images+=("$tag")
  fi
  mkdir -p "$repo_dir/images"
  staging="$(mktemp -d "$repo_dir/images/.export.XXXXXXXX")"
  trap 'rm -rf -- "$staging"' EXIT
  package="$staging/$name"
  mkdir -p "$package/deploy/environments" "$package/docs"
  cp "$repo_dir/deploy.sh" "$package/"
  cp "$repo_dir/deploy/docker-compose.app.yml" "$repo_dir/deploy/docker-compose.middleware.yml" "$package/deploy/"
  cp -R "$repo_dir/deploy/postgresql" "$package/deploy/"
  mkdir -p "$package/deploy/openresty"
  cp "$repo_dir/deploy/openresty/deepclaw.conf" "$package/deploy/openresty/"
  cp "$repo_dir/docs/生产发布与数据库迁移.md" "$package/docs/"
  for target_env in dev test pro; do
    source_dir="$repo_dir/deploy/environments/$target_env"
    target_dir="$package/deploy/environments/$target_env"
    mkdir -p "$target_dir"
    cp "$source_dir/config.env" "$source_dir/backend.env" "$target_dir/"
    [[ ! -f "$source_dir/docker-compose.override.yml" ]] || cp "$source_dir/docker-compose.override.yml" "$target_dir/"
    [[ ! -d "$source_dir/certs" ]] || cp -R "$source_dir/certs" "$target_dir/"
  done
  printf '%s\n' "${packaged_images[@]}" > "$package/release-images.txt"
  docker image save "${packaged_images[@]}" > "$package/images.tar"
  tar -cf "$staging/package.tar" -C "$staging" "$name"
  mv -f "$staging/package.tar" "$repo_dir/images/$name.tar"
  echo "部署包已导出至 $repo_dir/images/$name.tar"
}

if [[ "${1:-}" == dev && "${2:-}" == save ]]; then
  shift
fi

environment="${1:-}"
case "$environment" in
  -h|--help|help|"")
    usage
    exit 0
    ;;
  build|publish)
    if [[ $# -lt 2 || $# -gt 3 ]]; then usage >&2; exit 2; fi
    set_image_tag "$2" "${3:-$default_image_repository}"
    build_backend_image
    if [[ "$1" == publish ]]; then
      docker push "$backend_tag"
    fi
    echo "$backend_tag"
    exit 0
    ;;
  save)
    shift
    scope=all
    case "${1:-}" in app|backend|middleware|rustfs|postgres|gateway) scope="$1"; shift ;; esac
    [[ "$scope" != backend ]] || scope=app
    save_package "$scope" "${1:-}" "${2:-$default_image_repository}"
    exit 0
    ;;
  dev|test|pro)
    shift
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

environment_dir="deploy/environments/$environment"
release_file="$repo_dir/$environment_dir/config.env"
[[ "$environment" != dev ]] || release_file="${DEV_ENV_FILE:-$release_file}"
[[ "$environment" == dev ]] || release_file="${RELEASE_ENV_FILE:-$release_file}"
export DEFAULT_BACKEND_ENV_FILE="$environment_dir/backend.env"
export DEFAULT_BACKEND_LOCAL_ENV_FILE="$environment_dir/backend.local.env"
override="$repo_dir/$environment_dir/docker-compose.override.yml"
[[ ! -f "$override" ]] || compose_files+=(-f "$override")
[[ -f "$release_file" ]] || { echo "配置文件不存在 $release_file。" >&2; exit 2; }

action="${1:-}"
case "$action" in
  deploy)
    shift
    scope=all
    case "${1:-}" in app|backend|middleware|rustfs|postgres|gateway) scope="$1"; shift ;; esac
    [[ "$scope" != backend ]] || scope=app
    [[ $# -le 1 ]] || { usage >&2; exit 2; }

    if [[ -f "$repo_dir/release-images.txt" ]]; then
      declare -A packaged=()
      while IFS= read -r image; do
        image="${image%$'\r'}"
        name="${image##*/}"
        service="${name%:*}"
        case "$service" in backend|rustfs|postgres|openresty) packaged[$service]="$image" ;; *) echo "未知镜像 $image" >&2; exit 2 ;; esac
      done < "$repo_dir/release-images.txt"
      if [[ "$scope" == all ]]; then
        scope="$(package_scope_from_manifest packaged)"
      fi
      [[ "$scope" != unknown ]] || { echo "无法识别部署包范围。" >&2; exit 2; }
      [[ -f "$repo_dir/images.tar" ]] || { echo "部署包缺少 images.tar。" >&2; exit 2; }
      docker image load --input "$repo_dir/images.tar" >/dev/null
      [[ -z "${packaged[backend]:-}" ]] || export BACKEND_IMAGE="${packaged[backend]}"
      [[ -z "${packaged[rustfs]:-}" ]] || export RUSTFS_IMAGE="${packaged[rustfs]}"
      [[ -z "${packaged[postgres]:-}" ]] || export POSTGRES_IMAGE="${packaged[postgres]}"
      [[ -z "${packaged[openresty]:-}" ]] || export GATEWAY_IMAGE="${packaged[openresty]}"
      compose config --quiet
      case "$scope" in
        all) deploy_release all local ;;
        app) deploy_release app local ;;
        middleware) deploy_middleware local ;;
        rustfs) deploy_rustfs local ;;
        postgres) deploy_postgres local ;;
        gateway) deploy_gateway local ;;
      esac
      exit 0
    fi

    case "$scope" in
      rustfs) deploy_rustfs online; exit 0 ;;
      postgres) deploy_postgres online; exit 0 ;;
      middleware) deploy_middleware online; exit 0 ;;
      gateway) deploy_gateway online; exit 0 ;;
    esac
    if [[ "$environment" != dev && $# -eq 0 && "$scope" != all && "$scope" != app ]]; then
      usage >&2
      exit 2
    fi
    if [[ $# -gt 0 ]]; then
      export RELEASE_TAG="$1"
      if [[ "$environment" == dev ]]; then
        set_image_tag "$1" "$default_image_repository"
        docker image inspect "$backend_tag" >/dev/null || { echo "镜像不存在 $backend_tag" >&2; exit 1; }
        export BACKEND_IMAGE="$backend_tag"
      else
        repository="$(sed -n 's/^# IMAGE_REPOSITORY=//p' "$release_file" | head -n1)"
        [[ -n "$repository" ]] || { echo "请在发布配置中填写 IMAGE_REPOSITORY。" >&2; exit 2; }
        image="$repository/backend:$1"
        BACKEND_IMAGE="$(pin_image "$image")"
        export BACKEND_IMAGE
      fi
    else
      [[ "$environment" == dev ]] || { echo "$environment 部署应用时必须指定 TAG。" >&2; exit 2; }
      set_image_tag dev "$default_image_repository"
      export BACKEND_IMAGE="$backend_tag"
      build_backend_image
    fi
    compose config --quiet
    if [[ "$environment" != dev ]]; then
      deploy_release "$scope" online
    else
      deploy_release "$scope" local
    fi
    ;;
  deploy-local)
    shift
    scope=all
    case "${1:-}" in app|backend) scope=app; shift ;; esac
    [[ $# -ge 1 && $# -le 2 && "$environment" != dev ]] || { usage >&2; exit 2; }
    set_image_tag "$1" "${2:-$default_image_repository}"
    export BACKEND_IMAGE="$backend_tag"
    compose config --quiet
    deploy_release "$scope" local
    ;;
  ps)
    compose --profile gateway --profile postgres ps --all "${@:2}"
    ;;
  logs)
    shift
    compose --profile gateway --profile postgres logs --tail=200 "$@"
    ;;
  db-check)
    compose exec -T backend python -c 'from deepclaw.web_backend.postgres_migrate import check_postgres_version; check_postgres_version(); print("数据库版本匹配。")'
    ;;
  restart)
    service="${2:-}"
    if [[ "$service" == postgres ]]; then
      mapfile -t postgres_args < <(postgres_compose_args)
      compose "${postgres_args[@]}" restart postgres
    elif [[ "$service" == gateway ]]; then
      compose --profile gateway restart gateway
    elif [[ "$service" == rustfs ]]; then
      compose restart rustfs
    else
      compose restart backend
    fi
    ;;
  down)
    service="${2:-}"
    if [[ "$service" == gateway ]]; then
      compose --profile gateway rm --stop --force gateway
    else
      mapfile -t postgres_args < <(postgres_compose_args)
      compose --profile gateway down
      compose "${postgres_args[@]}" down
    fi
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac