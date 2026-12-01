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

DEPLOY_STAGE_INDEX=0
DEPLOY_STARTED_AT="$(date +%s)"

deploy_stage() {
  DEPLOY_STAGE_INDEX=$((DEPLOY_STAGE_INDEX + 1))
  printf '\n[%s] [阶段 %02d] %s\n' "$(date +%H:%M:%S)" "$DEPLOY_STAGE_INDEX" "$1"
}

deploy_step() {
  printf '[%s]          -> %s\n' "$(date +%H:%M:%S)" "$1"
}

deploy_ok() {
  printf '[%s]          OK %s\n' "$(date +%H:%M:%S)" "$1"
}

deploy_fail() {
  local exit_code="${1:-1}"
  printf '\n[%s]          FAIL 部署失败，停在阶段 %02d，退出码 %s\n' \
    "$(date +%H:%M:%S)" "$DEPLOY_STAGE_INDEX" "$exit_code" >&2
}

deploy_finish() {
  printf '\n[%s] 部署完成，总耗时 %ss\n' \
    "$(date +%H:%M:%S)" "$(( $(date +%s) - DEPLOY_STARTED_AT ))"
}

trap 'deploy_fail $?' ERR

compose() {
  docker compose --env-file "$release_file" "${compose_files[@]}" "$@"
}

# 从 Compose 解析宿主机挂载路径，转换为绝对路径。
# Args:
#   $1: 覆盖默认路径的 Compose 配置键，可传入空字符串。
#   $2: 该键为空时，相对 DATA_BASE_DIR 的路径。
host_mount_path() {
  local key="$1" fallback="$2" values path base
  values="$(compose config --environment)" || return
  base="$(sed -n 's/^DATA_BASE_DIR=//p' <<< "$values" | tail -n1)"
  path=""
  if [[ -n "$key" ]]; then
    path="$(sed -n "s/^$key=//p" <<< "$values" | tail -n1)"
  fi
  path="${path%'\r'}"
  base="${base%'\r'}"
  if [[ -z "$path" ]]; then
    path="${base%/}/$fallback"
  fi
  # 未设置 DATA_BASE_DIR 时，相对路径由 repo_dir 解析，与 Compose 的相对路径规则一致。
  path="${path#./}"
  if command -v cygpath >/dev/null 2>&1; then
    path="$(cygpath -u "$path")" || return
  fi
  [[ "$path" == /* ]] || path="$repo_dir/$path"
  realpath -m -- "$path"
}

# 优先以当前用户执行宿主机文件操作，失败时尝试 sudo。
# Args:
#   $@: 要执行的命令和参数。
prepare_host_files() {
  "$@" || run_host_sudo "$@"
}

# 提升宿主机文件操作权限；自动化部署不允许交互输入密码。
# Args:
#   $@: 要执行的命令和参数。
run_host_sudo() {
  command -v sudo >/dev/null 2>&1 || return 1
  if ( -t 0 || -t 2 ); then
    sudo "$@"
  else
    sudo -n "$@"
  fi
}

# 初始化宿主机目录，已存在的目录保留现状。
# Args:
#   $1: 宿主机路径。
ensure_host_directory() {
  local path="$1"
  [[ -d "$path" ]] && return 0
  deploy_step "创建宿主机目录 $path"
  if ! prepare_host_files mkdir -p -- "$path"; then
    echo "无法创建 $path。请检查宿主机目录权限或 sudo 权限。" >&2
    return 1
  fi
}

# 从源码或离线包准备只读配置模板，保留宿主机已有文件。
# Args:
#   $1: 宿主机目录。
#   $@: 目录参数之后为模板文件列表。
seed_host_config() {
  local directory="$1" source filename
  shift
  ensure_host_directory "$directory" || return
  for source in "$@"; do
    filename="${source##*/}"
    if [[ ! -e "$directory/$filename" ]]; then
      deploy_step "准备宿主机配置 $directory/$filename"
      prepare_host_files cp -n -- "$source" "$directory/$filename" || return
    fi
  done
}

acquire_deploy_lock() {
  local lock_file="${XDG_RUNTIME_DIR:-/tmp}/deepclaw-release.lock"
  if ! command -v flock >/dev/null 2>&1; then
    deploy_step "当前环境不支持 flock，按单机模式继续"
    return 0
  fi
  exec 9>"$lock_file"
  if ! flock -n 9; then
    echo "已有部署操作正在执行。" >&2
    exit 1
  fi
  deploy_ok "部署锁已获取"
}

ensure_application_network() {
  deploy_step "检查 Docker 网络 deepclaw"
  if docker network inspect deepclaw >/dev/null 2>&1; then
    deploy_ok "Docker 网络已存在"
    return 0
  fi
  docker network create deepclaw >/dev/null
  deploy_ok "Docker 网络创建完成"
}

ensure_postgres_volume() {
  local volume="${POSTGRES_DATA_VOLUME:-}"
  if [[ -z "$volume" ]]; then
    volume="$(sed -n 's/^POSTGRES_DATA_VOLUME=//p' "$release_file" | tail -n1)"
  fi
  volume="${volume:-deepclaw-local-postgres-data}"
  deploy_step "检查 PostgreSQL 数据卷 $volume"
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    deploy_ok "PostgreSQL 数据卷已存在"
    return 0
  fi
  docker volume create "$volume" >/dev/null
  deploy_ok "PostgreSQL 数据卷创建完成"
}

prepare_image() {
  local image="$1"
  deploy_step "检查镜像 $image"
  if docker image inspect "$image" >/dev/null 2>&1; then
    deploy_ok "使用本地镜像 $image"
    return 0
  fi
  deploy_step "拉取镜像 $image"
  docker pull "$image"
  deploy_ok "镜像拉取完成 $image"
}

postgres_compose_args() {
  printf '%s\n' -p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres
}

deploy_rustfs() {
  local source="$1" image
  deploy_stage "部署 RustFS 对象存储"
  image="$(compose config --images rustfs)"
  if [[ "$source" == local ]]; then
    deploy_step "检查部署包 RustFS 镜像"
    docker image inspect "$image" >/dev/null
    deploy_ok "部署包 RustFS 镜像可用"
  else
    prepare_image "$image"
  fi
  ensure_application_network
  deploy_step "启动 RustFS 并等待健康检查"
  compose up -d --pull never --no-build --wait --wait-timeout 180 rustfs
  deploy_ok "RustFS 已健康"
}

deploy_postgres() {
  local source="$1" image
  deploy_stage "部署 PostgreSQL 数据库"
  mapfile -t postgres_args < <(postgres_compose_args)
  image="$(compose "${postgres_args[@]}" config --images postgres)"
  deploy_step "检查 PostgreSQL 镜像 $image"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    if [[ "$source" == local ]]; then
      echo "本地缺少 PostgreSQL 镜像 $image。" >&2
      return 1
    fi
    deploy_step "构建 PostgreSQL 镜像"
    compose "${postgres_args[@]}" build postgres
  fi
  deploy_ok "PostgreSQL 镜像可用"
  ensure_application_network
  ensure_postgres_volume
  deploy_step "启动 PostgreSQL 并等待健康检查"
  compose "${postgres_args[@]}" up -d --pull never --no-build --wait --wait-timeout 180 postgres
  deploy_ok "PostgreSQL 已健康"
}

require_backend() {
  local container health
  deploy_step "检查后端健康状态"
  container="$(compose ps --status running -q backend)"
  health=""
  if [[ -n "$container" ]]; then
    health="$(docker inspect --format '{{.State.Health.Status}}' "$container")"
  fi
  if [[ "$health" != healthy ]]; then
    echo "当前环境的后端未就绪，请先部署 app 或 backend。" >&2
    return 1
  fi
  deploy_ok "后端健康"
}

require_rustfs() {
  local container
  deploy_step "检查 RustFS 健康状态"
  container="$(compose ps --status running -q rustfs)"
  if [[ -z "$container" ]] || [[ "$(docker inspect --format '{{.State.Health.Status}}' "$container")" != healthy ]]; then
    echo "当前环境的 RustFS 未就绪，请先部署 rustfs 或 middleware。" >&2
    return 1
  fi
  deploy_ok "RustFS 健康"
}

deploy_gateway() {
  local source="$1" image config_dir cert_dir
  deploy_stage "部署 OpenResty 网关"
  require_backend
  # 网关配置从仓库的 deploy/openresty 只读挂载，部署前确认模板存在。
  config_dir="$repo_dir/deploy/openresty"
  if [[ ! -f "$config_dir/deepclaw.conf" ]]; then
    echo "缺少网关配置 $config_dir/deepclaw.conf。" >&2
    return 1
  fi
  deploy_ok "网关配置已就绪 $config_dir/deepclaw.conf"
  cert_dir="$(host_mount_path GATEWAY_CERT_DIR certs)" || return
  ensure_host_directory "$cert_dir" || return
  if [[ ! -f "$cert_dir/deepclaw.crt" || ! -f "$cert_dir/deepclaw.key" ]]; then
    echo "请在 $cert_dir 放置 deepclaw.crt 和 deepclaw.key 后再部署网关。" >&2
    return 1
  fi
  image="$(compose --profile gateway config --images gateway)"
  if [[ "$source" == local ]]; then
    deploy_step "检查部署包 OpenResty 镜像"
    docker image inspect "$image" >/dev/null
    deploy_ok "部署包 OpenResty 镜像可用"
  else
    prepare_image "$image"
  fi
  ensure_application_network
  deploy_step "启动 OpenResty 并等待健康检查"
  compose --profile gateway up -d --pull never --no-build --wait --wait-timeout 90 gateway
  deploy_ok "OpenResty 已健康"
}

deploy_middleware() {
  local source="$1"
  deploy_stage "部署全部基础服务"
  ensure_application_network
  ensure_postgres_volume
  deploy_rustfs "$source"
  deploy_postgres "$source"
  require_backend
  deploy_gateway "$source"
  deploy_ok "全部基础服务部署完成"
}

build_backend_image() {
  deploy_stage "构建后端镜像"
  if [[ ! -f "$repo_dir/frontend/out/index.html" ]]; then
    echo "请先在 frontend 目录执行 pnpm build，生成 frontend/out。" >&2
    exit 2
  fi
  deploy_step "$backend_tag"
  docker build -t "$backend_tag" "$repo_dir"
  deploy_ok "后端镜像构建完成"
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
  deploy_stage "准备应用发布，范围 $scope"
  image="$(compose config --images backend)"
  deploy_step "检查应用镜像"
  if [[ "$source" == local ]]; then
    docker image inspect "$image" >/dev/null
    deploy_ok "本地应用镜像可用"
  else
    [[ "$image" =~ @sha256:[0-9a-f]{64}$ ]] || { echo "发布镜像必须使用 sha256 摘要。" >&2; exit 2; }
    deploy_step "拉取固定摘要的应用镜像"
    compose pull backend
    deploy_ok "应用镜像拉取完成"
  fi
  if [[ "$scope" == all ]]; then
    deploy_rustfs online
    deploy_postgres online
  else
    require_rustfs
  fi
  deploy_stage "执行数据库迁移"
  deploy_step "运行 deepclaw.web_backend.postgres_migrate"
  if ! compose run --rm --no-deps --pull never migrate; then
    echo "数据库迁移失败，发布已停止。" >&2
    exit 1
  fi
  deploy_ok "数据库迁移完成"
  deploy_stage "启动后端应用"
  deploy_step "更新 backend 容器并等待健康检查"
  compose up -d --pull never --no-build --no-deps --wait --wait-timeout 180 backend
  deploy_ok "后端已健康"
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
    deploy_stage "加载部署配置"
    deploy_step "部署环境 $environment"
    deploy_step "配置文件 $release_file"
    deploy_ok "部署配置加载完成"
    scope=all
    case "${1:-}" in app|backend|middleware|rustfs|postgres|gateway) scope="$1"; shift ;; esac
    [[ "$scope" != backend ]] || scope=app
    [[ $# -le 1 ]] || { usage >&2; exit 2; }

    if [[ -f "$repo_dir/release-images.txt" ]]; then
      deploy_stage "加载离线部署包"
      deploy_step "读取 release-images.txt"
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
      deploy_step "导入 images.tar"
      docker image load --input "$repo_dir/images.tar" >/dev/null
      deploy_ok "离线镜像导入完成"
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
      deploy_finish
      exit 0
    fi

    case "$scope" in
      rustfs) deploy_rustfs online; deploy_finish; exit 0 ;;
      postgres) deploy_postgres online; deploy_finish; exit 0 ;;
      middleware) deploy_middleware online; deploy_finish; exit 0 ;;
      gateway) deploy_gateway online; deploy_finish; exit 0 ;;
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
    deploy_finish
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
    deploy_finish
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