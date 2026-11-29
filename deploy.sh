#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
default_image_repository=deepclaw
compose_files=(-f "$repo_dir/docker-compose.production.yml")

# 显示部署和运维命令。
usage() {
  cat <<'EOF'
用法
  bash deploy.sh build TAG [IMAGE_REPOSITORY]   在本地构建后端镜像
  bash deploy.sh publish TAG IMAGE_REPOSITORY   构建并推送后端镜像
  bash deploy.sh dev deploy [TAG]               构建并启动开发服务，默认版本为 dev
  bash deploy.sh dev ps|logs|restart|down       管理开发服务
  bash deploy.sh save [TAG] [IMAGE_REPOSITORY]  打包本地镜像、环境配置和部署脚本，默认版本为 dev
  bash deploy.sh dev save [TAG]                导出开发镜像，默认版本为 dev
  bash deploy.sh pro deploy TAG                 按版本拉取镜像、迁移数据库并启动
  bash deploy.sh pro deploy                     使用发布配置中已有的镜像摘要发布
  bash deploy.sh pro deploy                     在解压目录使用部署包中的镜像发布
  bash deploy.sh pro deploy-local TAG [IMAGE_REPOSITORY]  使用已导入的本地镜像发布
  bash deploy.sh pro ps                         查看服务状态
  bash deploy.sh pro logs [参数]                查看日志，默认最近 200 行
  bash deploy.sh pro db-check                   核对运行中的后端与数据库版本
  bash deploy.sh pro restart                    重启现有容器并等待健康检查
  bash deploy.sh pro down                       停止并移除应用容器

IMAGE_REPOSITORY 示例为 registry.example.com/deepclaw。
build 省略 IMAGE_REPOSITORY 时使用 deepclaw 作为镜像名前缀。
配置位于 deploy/environments/{dev,test,pro}，test 与 pro 支持同一组子命令。
EOF
}

# 校验发布标签。参数为后端共用的版本标签。
require_tag() {
  if [[ ! "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ || "${1,,}" == latest ]]; then
    echo "请指定明确的发布版本，例如 1.0.0。" >&2
    exit 2
  fi
}

# 使用当前环境的 Compose 配置。参数会传给 Docker Compose。
compose() {
  docker compose --env-file "$release_file" "${compose_files[@]}" "$@"
}

# 获取同一主机上的部署锁，由当前脚本进程持有。
# Args: 无。
acquire_deploy_lock() {
  local lock_file="${XDG_RUNTIME_DIR:-/tmp}/deepclaw-release.lock"
  exec 9>"$lock_file"
  if ! flock -n 9; then
    echo "已有部署操作正在执行。" >&2
    exit 1
  fi
}

# 准备镜像、迁移数据库并等待后端通过健康检查。
# Args:
#   $1: 可选。--local 使用本地镜像，归档路径用于离线导入，省略时拉取固定摘要的镜像。
deploy_release() {
  local image_source="${1:-}"
  local images image running
  local -a release_images running_services

  acquire_deploy_lock
  images="$(compose config --images backend)"
  mapfile -t release_images <<< "$images"
  if [[ ${#release_images[@]} -ne 1 || -z "${release_images[0]}" ]]; then
    echo "生产配置须指定一份后端镜像。" >&2
    return 2
  fi

  if [[ -n "$image_source" ]]; then
    if [[ "$image_source" != --local ]]; then
      docker image load < "$image_source"
    fi
    docker image inspect "${release_images[@]}" >/dev/null
  else
    for image in "${release_images[@]}"; do
      if [[ ! "$image" =~ @sha256:[0-9a-f]{64}$ ]]; then
        echo "后端镜像须引用固定的 sha256 摘要。" >&2
        return 2
      fi
    done
    compose pull backend
  fi

  running="$(compose ps --status running --services backend)"
  if [[ -n "$running" ]]; then
    compose stop backend
  fi

  if ! compose run --rm --no-deps --pull never migrate; then
    if [[ -n "$running" ]]; then
      mapfile -t running_services <<< "$running"
      compose start "${running_services[@]}" || true
    fi
    echo "数据库迁移失败，已停止本次发布。请检查迁移日志和原服务状态。" >&2
    return 1
  fi

  if ! compose up -d --pull never --no-build --wait --wait-timeout 180 backend; then
    echo "迁移已提交，应用未通过健康检查。请检查日志并按发布文档处理回退。" >&2
    return 1
  fi

  echo "后端已通过健康检查。"
}

# 设置后端镜像标签。参数为版本与镜像名前缀。
set_image_tags() {
  local version="$1" image_repository="${2%/}"
  require_tag "$version"
  [[ -n "$image_repository" ]] || { usage >&2; exit 2; }
  backend_tag="$image_repository/backend:$version"
}

# 构建已设置标签的后端镜像。静态前端必须已经导出到 frontend/out。
build_images() {
  if [[ ! -f "$repo_dir/frontend/out/index.html" ]]; then
    echo "请先在 frontend 目录执行 pnpm build，生成 frontend/out。" >&2
    exit 2
  fi
  docker build -t "$backend_tag" "$repo_dir"
}

# 将版本镜像解析为不可变摘要。参数为带标签的完整镜像引用。
pin_image() {
  local image="$1" digest
  digest="$(docker buildx imagetools inspect "$image" --format '{{.Manifest.Digest}}')" || return
  if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "无法解析镜像摘要 $image" >&2
    return 1
  fi
  printf '%s@%s\n' "${image%:*}" "$digest"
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
    if [[ $# -ne 3 && ! ( "$1" == build && $# -eq 2 ) ]]; then
      usage >&2
      exit 2
    fi
    set_image_tags "$2" "${3-$default_image_repository}"
    build_images
    if [[ "$1" == publish ]]; then
      docker push "$backend_tag"
      echo "镜像已发布。部署时使用 bash deploy.sh pro deploy $2。"
    else
      printf '本地镜像已构建\n  %s\n' "$backend_tag"
    fi
    exit 0
    ;;
  save)
    [[ $# -le 3 ]] || { usage >&2; exit 2; }
    version="${2-dev}"
    set_image_tags "$version" "${3-$default_image_repository}"
    docker image inspect "$backend_tag" >/dev/null
    archive_dir="$repo_dir/images"
    archive="$archive_dir/deepclaw-$version.tar"
    mkdir -p "$archive_dir"
    staging="$(mktemp -d "$archive_dir/.export.XXXXXXXX")"
    # 删除本次创建的临时 staging 目录，保留最终归档。
    trap 'rm -rf -- "$staging"' EXIT
    package="$staging/deepclaw-$version"
    mkdir -p "$package/deploy/environments" "$package/docs"
    cp "$repo_dir/deploy.sh" "$repo_dir/docker-compose.production.yml" "$package/"
    cp "$repo_dir/docs/生产发布与数据库迁移.md" "$package/docs/"
    for target in dev test pro; do
      source_dir="$repo_dir/deploy/environments/$target"
      target_dir="$package/deploy/environments/$target"
      mkdir -p "$target_dir"
      cp "$source_dir/config.env" "$source_dir/backend.env" "$target_dir/"
      if [[ -f "$source_dir/docker-compose.override.yml" ]]; then
        cp "$source_dir/docker-compose.override.yml" "$target_dir/"
      fi
    done
    printf '%s\n' "$backend_tag" > "$package/release-images.txt"
    docker image save "$backend_tag" > "$package/images.tar"
    tar -cf "$staging/package.tar" -C "$staging" "${package##*/}"
    mv -f -- "$staging/package.tar" "$archive"
    printf '部署包已导出至 %s\n' "$archive"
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
if [[ "$environment" == dev ]]; then
  release_file="${DEV_ENV_FILE:-$release_file}"
else
  release_file="${RELEASE_ENV_FILE:-$release_file}"
fi
export DEFAULT_BACKEND_ENV_FILE="$environment_dir/backend.env"
export DEFAULT_BACKEND_LOCAL_ENV_FILE="$environment_dir/backend.local.env"
override="$repo_dir/$environment_dir/docker-compose.override.yml"
if [[ -f "$override" ]]; then
  compose_files+=(-f "$override")
fi

if [[ ! -f "$release_file" ]]; then
  echo "配置文件不存在 $release_file。" >&2
  exit 2
fi

action="${1:-}"
case "$action" in
  deploy)
    [[ $# -le 2 ]] || { usage >&2; exit 2; }
    if [[ $# -eq 1 && -f "$repo_dir/release-images.txt" ]]; then
      mapfile -t packaged_images < "$repo_dir/release-images.txt"
      [[ ${#packaged_images[@]} -eq 1 && -f "$repo_dir/images.tar" ]] || {
        echo "部署包缺少完整的镜像清单或镜像归档。" >&2; exit 2;
      }
      export BACKEND_IMAGE="${packaged_images[0]}"
      if [[ "$environment" != dev ]]; then
        deploy_release "$repo_dir/images.tar"
        exit 0
      fi
      compose config --quiet
      docker image load < "$repo_dir/images.tar"
      compose up -d --no-build --pull never --wait --wait-timeout 180 backend
      exit 0
    fi
    if [[ "$environment" == dev ]]; then
      set_image_tags "${2-dev}" "$default_image_repository"
      compose config --quiet
      build_images
      BACKEND_IMAGE="$backend_tag" compose up -d --no-build --pull never --wait --wait-timeout 180 backend
      exit 0
    fi
    if [[ $# -eq 2 ]]; then
      require_tag "$2"
      export RELEASE_TAG="$2"
      images="$(BACKEND_IMAGE= compose config --images backend)"
      backend_tag=""
      while IFS= read -r image; do
        case "$image" in
          */backend:"$RELEASE_TAG") backend_tag="$image" ;;
        esac
      done <<< "$images"
      if [[ -z "$backend_tag" || "$backend_tag" == deepclaw/backend:* ]]; then
        echo "请在发布配置中填写 IMAGE_REPOSITORY。" >&2
        exit 2
      fi
      BACKEND_IMAGE="$(pin_image "$backend_tag")"
      export BACKEND_IMAGE
    fi
    deploy_release
    exit 0
    ;;
  deploy-local)
    [[ "$environment" != dev && $# -ge 2 && $# -le 3 ]] || { usage >&2; exit 2; }
    set_image_tags "$2" "${3-$default_image_repository}"
    export BACKEND_IMAGE="$backend_tag"
    deploy_release --local
    exit 0
    ;;
  ps|db-check|restart|down)
    [[ $# -eq 1 ]] || { usage >&2; exit 2; }
    ;;
  logs)
    shift
    compose logs --tail=200 "$@"
    exit
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

case "$action" in
  ps)
    compose ps --all
    ;;
  db-check)
    compose exec -T backend python -c \
      'from deepclaw.web_backend.postgres_migrate import check_postgres_version; check_postgres_version(); print("数据库版本匹配。")'
    ;;
  restart|down)
    if [[ "$environment" != dev ]]; then
      acquire_deploy_lock
    fi
    if [[ "$action" == restart ]]; then
      compose restart backend
      compose start --wait --wait-timeout 180 backend
    else
      compose down
    fi
    ;;
esac
