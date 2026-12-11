#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
default_image_repository=deepclaw
compose_files=(--project-directory "$repo_dir"
  -f "$repo_dir/deploy/docker-compose.app.yml"
  -f "$repo_dir/deploy/docker-compose.middleware.yml")

# 显示部署和运维命令。
usage() {
  cat <<'EOF'
用法
  bash deploy/deploy.sh build TAG [IMAGE_REPOSITORY]   按 pro/config.env 在本地构建后端镜像
  bash deploy/deploy.sh publish TAG IMAGE_REPOSITORY   构建并推送后端镜像
  bash deploy/deploy.sh {local|dev} deploy [app|backend] [TAG]   部署应用，省略 TAG 自动构建
  bash deploy/deploy.sh ENV deploy [middleware|rustfs|postgres|gateway]   部署基础服务
  bash deploy/deploy.sh ENV restart [backend|rustfs|postgres|gateway]     单独重启服务
  bash deploy/deploy.sh ENV ps|logs|db-check|down      运维命令
  bash deploy/deploy.sh save [all|app|middleware|rustfs|postgres|gateway] TAG [IMAGE_REPOSITORY]
  bash deploy/deploy.sh {local|dev|test|pro} save [...] [TAG] [IMAGE_REPOSITORY]   按环境配置导出部署包
  bash deploy/deploy.sh {test|pro} deploy [app] TAG    按版本发布或导入部署包
  bash deploy/deploy.sh {test|pro} deploy-local [app] TAG [IMAGE_REPOSITORY]   使用已导入的本地镜像发布

IMAGE_REPOSITORY 示例为 registry.example.com/deepclaw。
app 表示后端应用，前端静态资源随后端镜像发布。
save 省略范围时打包后端、RustFS、PostgreSQL 和 OpenResty。
整套部署包输出到仓库的 images/deepclaw-TAG.tar。
配置位于 deploy/environments/{local,dev,test,pro}，local 与 dev 用于本机开发，test 与 pro 支持发布子命令。
部署时会创建缺失的宿主机挂载目录、准备 PostgreSQL 初始化脚本，并在旧数据挂载残留时询问迁移方式。
自动化可在 deploy 或 deploy-local 后指定 --migrate-data 或 --fresh-data。
在目标机解压部署包后，从解压目录的顶层执行 bash deploy/deploy.sh pro deploy TAG。
如果当前已在 deploy 目录，可直接执行 bash deploy.sh pro deploy TAG。
EOF
}

# 校验发布标签，参数为版本标签。
require_tag() {
  if [[ -z "${1:-}" || ! "$1" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ || "${1,,}" == latest ]]; then
    echo "请指定明确的发布版本，例如 1.0.0。" >&2
    exit 2
  fi
}

DEPLOY_STAGE_INDEX=0
DEPLOY_STARTED_AT="$(date +%s)"

# 输出部署阶段标题。
# Args:
#   $1: 当前阶段说明。
deploy_stage() {
  DEPLOY_STAGE_INDEX=$((DEPLOY_STAGE_INDEX + 1))
  printf '\n[%s] [阶段 %02d] %s\n' "$(date +%H:%M:%S)" "$DEPLOY_STAGE_INDEX" "$1"
}

# 输出当前阶段中的具体操作。
# Args:
#   $1: 操作说明。
deploy_step() {
  printf '[%s]          -> %s\n' "$(date +%H:%M:%S)" "$1"
}

# 输出阶段或步骤完成状态。
# Args:
#   $1: 完成说明。
deploy_ok() {
  printf '[%s]          OK %s\n' "$(date +%H:%M:%S)" "$1"
}

# 等待同阶段的全部任务，返回第一个失败任务的退出码。
# Args:
#   $@: 按 PID、任务说明交替传入的参数。
wait_deploy_jobs() {
  local result=0 status
  while [[ $# -gt 0 ]]; do
    if wait "$1"; then
      :
    else
      status=$?
      printf '%s失败，退出码 %s。\n' "$2" "$status" >&2
      if [[ "$result" -eq 0 ]]; then
        result="$status"
      fi
    fi
    shift 2
  done
  return "$result"
}

# 在命令异常退出时输出当前阶段和失败状态。
# Args:
#   $1: 失败命令的退出码。
deploy_fail() {
  local exit_code="${1:-1}"
  printf '\n[%s]          FAIL 部署失败，停在阶段 %02d，退出码 %s\n' \
    "$(date +%H:%M:%S)" "$DEPLOY_STAGE_INDEX" "$exit_code" >&2
}

DEPLOY_FINISHED=0

# 无论命令错误还是主动 return 1 退出，都明确输出失败状态。
# Args:
#   $1: 脚本退出码。
deploy_on_exit() {
  local exit_code="${1:-0}"
  [[ "$exit_code" -eq 0 || "$DEPLOY_FINISHED" -eq 1 ]] || deploy_fail "$exit_code"
}

trap 'deploy_fail $?' ERR
trap 'deploy_on_exit $?' EXIT

# 使用当前环境的 Compose 配置。参数会传给 Docker Compose。
compose() {
  docker compose --env-file "$release_file" "${compose_files[@]}" "$@"
}

# 输出 Compose 插值使用的基础环境变量，兼容不支持 config --environment 的旧版本。
# Args:
#   无。
compose_environment_values() {
  local line name value rest token ref replacement
  local single_quoted="^[[:space:]]*'([^']*)'[[:space:]]*(#.*)?$"
  local double_quoted='^[[:space:]]*"([^"]*)"[[:space:]]*(#.*)?$'
  local -A file_values=()
  if compose config --help 2>&1 | grep -Fq -- "--environment"; then
    compose config --environment
    return
  fi
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    name="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    if [[ -v $name ]]; then
      file_values["$name"]="${!name}"
      continue
    fi
    if [[ "$value" =~ $single_quoted ]]; then
      file_values["$name"]="${BASH_REMATCH[1]}"
      continue
    elif [[ "$value" =~ $double_quoted ]]; then
      value="${BASH_REMATCH[1]}"
    fi
    rest="$value"
    value=""
    while [[ "$rest" =~ \$\{([A-Za-z_][A-Za-z0-9_]*)\} ]]; do
      token="${BASH_REMATCH[0]}"
      ref="${BASH_REMATCH[1]}"
      if [[ -v $ref ]]; then
        replacement="${!ref}"
      elif [[ -n "${file_values[$ref]+set}" ]]; then
        replacement="${file_values[$ref]}"
      else
        replacement=""
      fi
      value+="${rest%%"$token"*}$replacement"
      rest="${rest#*"$token"}"
    done
    file_values["$name"]="$value$rest"
  done < "$release_file"
  for name in "${!file_values[@]}"; do
    printf '%s=%s\n' "$name" "${file_values[$name]}"
  done
}

# 从 Compose 获取挂载路径，并转换为当前宿主机上的绝对路径。
# Args:
#   $1: 覆盖默认路径的 Compose 配置键，可传入空字符串。
#   $2: 该键为空时，相对于 DATA_BASE_DIR 的路径。
#   $3: 已读取的 Compose 环境变量，可省略。
host_mount_path() {
  local key="$1" fallback="$2" values path base
  values="${3:-}"
  if [[ -z "$values" ]]; then
    values="$(compose_environment_values)" || return
  fi
  base="$(sed -n 's/^DATA_BASE_DIR=//p' <<< "$values")"
  path=""
  if [[ -n "$key" ]]; then
    path="$(sed -n "s/^$key=//p" <<< "$values")"
  fi
  path="${path%$'\r'}"
  base="${base%$'\r'}"
  if [[ -z "$path" ]]; then
    [[ -n "$base" ]] || { echo "请在 $release_file 中设置 DATA_BASE_DIR。" >&2; return 1; }
    path="${base%/}/$fallback"
  fi
  if command -v cygpath >/dev/null 2>&1; then
    path="$(cygpath -u "$path")" || return
  fi
  [[ "$path" == /* ]] || path="$repo_dir/$path"
  realpath -m -- "$path"
}

# 给绑定卷按实际目录命名，路径变化时不会复用指向旧目录的卷。
# Args:
#   $1: 宿主机目录的绝对路径。
volume_path_suffix() {
  local digest
  digest="$(printf '%s' "$1" | sha256sum)" || return
  printf -- '-%s' "${digest:0:16}"
}

# 按当前宿主机路径解析绑定卷，再启动指定的 Compose 服务。
# Args:
#   $@: 传给 Compose 的完整 up 参数，包含项目选项。
compose_up() {
  local values data_base backend_data gateway_certs
  local data_suffix backend_suffix cert_suffix config_suffix
  values="$(compose_environment_values)" || return
  data_base="$(host_mount_path "" "" "$values")" || return
  backend_data="$(host_mount_path BACKEND_DATA_DIR data/backend "$values")" || return
  gateway_certs="$(host_mount_path GATEWAY_CERT_DIR certs "$values")" || return
  data_suffix="$(volume_path_suffix "$data_base")" || return
  backend_suffix="$(volume_path_suffix "$backend_data")" || return
  cert_suffix="$(volume_path_suffix "$gateway_certs")" || return
  config_suffix="$(volume_path_suffix "$repo_dir/deploy/openresty")" || return
  DATA_BASE_VOLUME_SUFFIX="$data_suffix" BACKEND_DATA_VOLUME_SUFFIX="$backend_suffix" \
    GATEWAY_CERT_VOLUME_SUFFIX="$cert_suffix" GATEWAY_CONFIG_VOLUME_SUFFIX="$config_suffix" \
    compose "$@"
}

# 提升宿主机文件操作权限，终端部署时允许输入 sudo 密码。
# Args:
#   $@: 要执行的命令和参数。
run_host_sudo() {
  case "$OSTYPE" in
    msys*|cygwin*) return 1 ;;
  esac
  command -v sudo >/dev/null 2>&1 || return 1
  if [[ -z "${data_action:-}" && ( -t 0 || -t 2 ) ]]; then
    sudo "$@"
  else
    sudo -n "$@"
  fi
}

# 优先以当前用户执行宿主机文件操作，失败时尝试 sudo。
# Args:
#   $@: 要执行的命令和参数。
prepare_host_files() {
  "$@" || run_host_sudo "$@"
}

# 初始化缺失的宿主机目录，保留已有目录的所有者和权限。
# Args:
#   $1: 宿主机路径。
#   $2: 新目录权限。
#   $3: 新目录的数字 UID 和 GID，可省略。
ensure_host_directory() {
  local path="$1" mode="$2" owner="${3:-}"
  local -a options=(-m "$mode")
  local -a run=(prepare_host_files)
  [[ ! -d "$path" ]] || return 0
  deploy_step "创建宿主机目录 $path"
  case "$OSTYPE" in
    msys*|cygwin*)
      if ! mkdir -p -- "$path"; then
        echo "无法创建 $path。请检查当前 Windows 账号的目录权限。" >&2
        return 1
      fi
      return 0
      ;;
  esac
  if [[ -n "$owner" && "$(uname -s)" == Linux ]]; then
    if [[ "$(id -u):$(id -g)" != "$owner" ]]; then
      options+=(-o "${owner%:*}" -g "${owner#*:}")
      if [[ "$(id -u)" != 0 ]]; then
        run=(run_host_sudo)
      fi
    fi
  fi
  if ! "${run[@]}" install -d "${options[@]}" -- "$path"; then
    echo "无法创建并初始化 $path（权限 $mode${owner:+，UID:GID $owner}）。请检查宿主机目录权限或 sudo 权限。" >&2
    return 1
  fi
}

# 初始化 Linux 数据目录，并在根目录属主不一致时通过服务镜像递归修正。
# Args:
#   $1: 固定的宿主机挂载路径。
#   $2: 新目录权限。
#   $3: 容器用户的数字 UID 和 GID。
#   $4: 已准备好的服务镜像。
ensure_container_data_directory() {
  local path="$1" mode="$2" owner="$3" image="$4" current_owner
  local parent staging mount_source
  if [[ "$(uname -s)" != Linux || "$(id -u)" == 0 || "$(id -u):$(id -g)" == "$owner" ]]; then
    ensure_host_directory "$path" "$mode" "$owner"
  elif [[ ! -d "$path" ]]; then
    parent="$(dirname -- "$path")"
    ensure_host_directory "$parent" 0755 || return
    if [[ ! -w "$parent" || ! -x "$parent" ]]; then
      ensure_host_directory "$path" "$mode" "$owner"
      return
    fi
    deploy_step "初始化宿主机目录 $path"
    staging="$(mktemp -d -- "$path.init.XXXXXXXX")" || return
    mount_source="${staging//\"/\"\"}"
    if ! MSYS_NO_PATHCONV=1 docker run --rm --pull never --network none --user 0:0 --entrypoint /bin/sh \
      --mount "type=bind,\"source=$mount_source\",target=/data-init" "$image" \
      -ec 'chmod "$1" /data-init && chown "$2" /data-init' sh "$mode" "$owner"; then
      rmdir -- "$staging"
      echo "无法通过 Docker 初始化 $path（权限 $mode，UID:GID $owner）。" >&2
      return 1
    fi
    if ! mv -nT -- "$staging" "$path"; then
      rmdir -- "$staging"
      return 1
    fi
    if [[ -d "$staging" ]]; then
      rmdir -- "$staging" || return
    fi
    [[ -d "$path" ]] || return
  fi
  current_owner="$(stat -c '%u:%g' -- "$path")" || {
    echo "无法读取 $path 的属主信息。" >&2
    return 1
  }
  [[ "$current_owner" != "$owner" ]] || return 0
  deploy_step "修正宿主机目录属主 $path（$current_owner -> $owner）"
  mount_source="${path//\"/\"\"}"
  if ! MSYS_NO_PATHCONV=1 docker run --rm --pull never --network none --user 0:0 --entrypoint /bin/sh \
    --mount "type=bind,\"source=$mount_source\",target=/data-init" "$image" \
    -ec 'chown -R "$1" /data-init && chmod "$2" /data-init' sh "$owner" "$mode"; then
    echo "无法修正 $path 的属主（权限 $mode，UID:GID $owner）。" >&2
    return 1
  fi
}

# 停止旧容器，通过同一文件系统上的临时目录复制并发布数据。
# Args:
#   $1: 旧容器 ID。
#   $2: 原数据目录。
#   $3: 新数据目录。
migrate_host_data() (
  local container="$1" source="$2" path="$3"
  local staging="" restart_old=false
  local -a run=()
  if [[ "$(uname -s)" != Linux ]]; then
    echo "自动迁移需在可访问旧挂载的 Linux Docker 宿主机上运行。" >&2
    return 1
  fi
  if [[ "$(id -u)" != 0 ]]; then
    run=(run_host_sudo)
  fi
  if [[ "$path/" == "$source/"* || "$source/" == "$path/"* ]]; then
    echo "原数据目录和新目录必须独立。请调整挂载路径后重试。" >&2
    return 1
  fi
  "${run[@]}" test -d "$source" || return
  ensure_host_directory "$(dirname -- "$path")" 0755 || return
  staging="$("${run[@]}" mktemp -d -- "$path.migrate.XXXXXXXX")" || return
  trap '
    status=$?
    if [[ -n "$staging" ]]; then
      "${run[@]}" rm -rf -- "$staging" || true
    fi
    if [[ "$status" != 0 && "$restart_old" == true ]]; then
      docker start "$container" >/dev/null || echo "请检查旧容器 $container 的启动状态。" >&2
    fi
    exit "$status"
  ' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  local running
  running="$(docker inspect --format '{{.State.Running}}' "$container")" || return
  if [[ "$running" == true ]]; then
    deploy_step "停止旧容器 $container"
    restart_old=true
    docker stop --time 60 "$container" >/dev/null || return
  fi
  deploy_step "复制 $source 到 $path"
  "${run[@]}" cp -aT -- "$source" "$staging" || return
  "${run[@]}" mv -T -- "$staging" "$path" || return
  staging=""
  deploy_ok "数据迁移完成，旧数据仍位于 $source"
)

# 核对 PostgreSQL 的物理数据目录是否适合原机复制。
# Args:
#   $1: 数据目录。
#   $2: 目标 PostgreSQL 镜像。
check_postgres_data_migration() {
  local source="$1" image="$2" old_major new_major links
  old_major="$(prepare_host_files cat "$source/PG_VERSION")" || return
  new_major="$(docker image inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$image" | sed -n 's/^PG_MAJOR=//p')" || return
  links="$(prepare_host_files find "$source" -type l -print -quit)" || return
  if [[ -z "$new_major" || "$old_major" != "$new_major" || -n "$links" ]]; then
    echo "PostgreSQL 主版本不匹配或数据目录含符号链接。请通过数据库备份和恢复迁移。" >&2
    return 1
  fi
}

# 通过控制终端读取旧数据的处理方式，回车取消部署。
# Args:
#   $1: 服务名。
#   $2: 旧数据目录。
#   $3: 新数据目录。
choose_data_action() {
  local service="$1" source="$2" path="$3" choice
  if ! {
    printf '\n%s 检测到旧数据挂载\n  原目录 %s\n  新目录 %s\n' "$service" "$source" "$path" >&3
    printf '%s\n' '  1) 迁移旧数据，停止旧容器后复制并继续部署' \
      '  2) 放弃迁移，使用空目录继续部署并保留旧数据' \
      '  3) 取消部署' >&3
    while true; do
      printf '请选择 [1/2/3，默认 3] ' >&3
      IFS= read -r -u 3 choice || choice=3
      case "$choice" in
        1) printf '%s\n' migrate; break ;;
        2) printf '%s\n' fresh; break ;;
        3|"") printf '%s\n' cancel; break ;;
        *) printf '请输入 1、2 或 3。\n' >&3 ;;
      esac
    done
  } 2>/dev/null 3<>/dev/tty; then
    echo "$service 的新数据目录 $path 为空。请在交互式终端重跑部署，或先恢复数据。" >&2
    return 1
  fi
}

# 创建服务的数据目录，检测到旧挂载时读取用户选择。
# Args:
#   $1: Compose 服务名。
#   $2: 容器内挂载目标。
#   $3: 新宿主机目录。
#   $4: 新目录权限。
#   $5: 容器用户的数字 UID 和 GID。
#   $6: 用于初始化目录的服务镜像，留空时直接在宿主机初始化。
#   $@: 上述参数之后为可选的 Compose 项目参数。
prepare_data_mount() {
  local service="$1" target="$2" path="$3" mode="$4" owner="$5" init_image="$6"
  local containers container source volume_name entries image selected_action
  shift 6
  containers="$(compose "$@" ps --all --quiet "$service")" || return
  while IFS= read -r container; do
    [[ -n "$container" ]] || continue
    source="$(docker inspect --format "{{range .Mounts}}{{if eq .Destination \"$target\"}}{{.Source}}{{end}}{{end}}" "$container")" || return
    volume_name="$(docker inspect --format "{{range .Mounts}}{{if and (eq .Destination \"$target\") (eq .Type \"volume\")}}{{.Name}}{{end}}{{end}}" "$container")" || return
    volume_name="${volume_name%$'\r'}"
    if [[ -n "$volume_name" ]]; then
      source="$(docker volume inspect --format '{{with .Options}}{{index . "device"}}{{end}}' "$volume_name")" || return
      if [[ -z "${source%$'\r'}" ]]; then
        echo "无法确认 $service 的旧卷 $volume_name 对应的宿主机目录，请核对旧数据挂载。" >&2
        return 1
      fi
    fi
    source="${source%$'\r'}"
    if [[ -n "$source" ]] && command -v cygpath >/dev/null 2>&1; then
      source="${source#/run/desktop/mnt/host}"
      source="$(cygpath -u "$source")" || return
    fi
    [[ -n "$source" ]] || continue
    source="$(realpath -m -- "$source")" || return
    [[ "$source" != "$path" ]] || continue
    entries=""
    if [[ -d "$path" ]]; then
      entries="$(prepare_host_files find "$path" -mindepth 1 -maxdepth 1 -print -quit)" || return
    fi
    [[ -z "$entries" ]] || continue
    selected_action="$data_action"
    if [[ -z "$selected_action" ]]; then
      selected_action="$(choose_data_action "$service" "$source" "$path")" || return
    fi
    case "$selected_action" in
      migrate)
        if [[ "$containers" == *$'\n'* ]]; then
          echo "$service 存在多个旧容器。请确认旧数据来源后再迁移。" >&2
          return 1
        fi
        if [[ "$service" == postgres ]]; then
          image="$(compose "$@" config --images postgres)" || return
          check_postgres_data_migration "$source" "$image" || return
        fi
        migrate_host_data "$container" "$source" "$path" || return
        ;;
      fresh)
        deploy_step "$service 将使用空目录 $path，旧数据保留在 $source"
        ;;
      *)
        echo "已取消 $service 的部署。" >&2
        return 1
        ;;
    esac
  done <<< "$containers"
  if [[ -n "$init_image" ]]; then
    ensure_container_data_directory "$path" "$mode" "$owner" "$init_image"
    return
  fi
  ensure_host_directory "$path" "$mode" "$owner"
}

# 从源码或离线包准备只读配置模板，保留宿主机已有文件。
# Args:
#   $1: 宿主机目录。
#   $@: 目录参数之后为模板文件列表。
seed_host_config() {
  local directory="$1" source filename
  shift
  ensure_host_directory "$directory" 0755 || return
  for source in "$@"; do
    filename="${source##*/}"
    if [[ ! -e "$directory/$filename" ]]; then
      deploy_step "准备宿主机配置 $directory/$filename"
      prepare_host_files cp -n -- "$source" "$directory/$filename" || return
    fi
  done
}

# 准备应用后端的持久化目录与日志目录。
# Args: 无。
prepare_backend_storage() {
  local backend_dir log_dir backend_image
  backend_dir="$(host_mount_path BACKEND_DATA_DIR data/backend)" || return
  backend_image="${BACKEND_IMAGE:-${IMAGE_REPOSITORY:-deepclaw}/backend:${RELEASE_TAG:-dev}}"
  prepare_data_mount backend /deepclaw/.deepclaw "$backend_dir" 0750 1000:1000 "$backend_image" || return
  log_dir="$(host_mount_path "" logs/backend)" || return
  ensure_container_data_directory "$log_dir" 0750 1000:1000 "$backend_image"
}

# 获取同一主机上的部署锁，由当前脚本进程持有。
# Args: 无。
acquire_deploy_lock() {
  local lock_file="${XDG_RUNTIME_DIR:-/tmp}/deepclaw-release.lock"
  if ! command -v flock >/dev/null 2>&1; then
    echo "当前环境不支持 flock，按单机模式继续部署。" >&2
    return 0
  fi
  exec 9>"$lock_file"
  if ! flock -n 9; then
    echo "已有部署操作正在执行。" >&2
    exit 1
  fi
}

# 准备基础服务镜像，优先使用本地缓存。
# Args:
#   $1: Compose 使用的镜像。
prepare_image() {
  local image="$1"
  deploy_step "检查镜像 $image"
  if docker image inspect "$image" >/dev/null 2>&1; then
    deploy_ok "使用本地镜像 $image"
    return 0
  fi
  deploy_step "拉取镜像 $image"
  docker pull "$image" || return
  deploy_ok "镜像拉取完成 $image"
}

# 确保应用与独立 PostgreSQL 容器可共用具名网络。
# Args: 无。
ensure_application_network() {
  local network_name=deepclaw
  if [[ "$environment" == local ]]; then
    network_name=deepclaw-local
  fi
  deploy_step "检查 Docker 网络 $network_name"
  if docker network inspect "$network_name" >/dev/null 2>&1; then
    deploy_ok "Docker 网络已存在"
    return 0
  fi
  docker network create "$network_name" >/dev/null || return
  deploy_ok "Docker 网络创建完成"
}

# 准备 RustFS 镜像和宿主机数据目录。
# Args:
#   $1: local 仅使用本地镜像，online 在镜像缺失时拉取。
prepare_rustfs() {
  local rustfs_image data_dir
  data_dir="$(host_mount_path "" data/rustfs)" || return
  rustfs_image="$(compose config --images rustfs)"
  if [[ "$1" == local ]]; then
    deploy_step "检查部署包 RustFS 镜像"
    docker image inspect "$rustfs_image" >/dev/null
    deploy_ok "部署包 RustFS 镜像可用"
  else
    prepare_image "$rustfs_image"
  fi
  prepare_data_mount rustfs /data "$data_dir" 0750 10001:10001 "$rustfs_image"
}

# 准备 PostgreSQL 镜像、初始化脚本和宿主机数据目录。
# Args:
#   $1: local 使用包内镜像，online 在本地镜像缺失时构建。
#   $@: 镜像来源后的参数传给 Compose。
prepare_postgres() {
  local source="$1" postgres_image data_dir init_dir
  shift
  data_dir="$(host_mount_path "" data/postgres)" || return
  init_dir="$(host_mount_path "" config/postgresql/initdb)" || return
  seed_host_config "$init_dir" "$repo_dir"/deploy/postgresql/initdb/*.sql || return
  postgres_image="$(compose "$@" config --images postgres)"
  deploy_step "检查 PostgreSQL 镜像 $postgres_image"
  if ! docker image inspect "$postgres_image" >/dev/null 2>&1; then
    if [[ "$source" == local ]]; then
      echo "本地缺少部署包中的 PostgreSQL 镜像 $postgres_image。" >&2
      return 1
    fi
    deploy_step "构建 PostgreSQL 镜像"
    if ! compose "$@" build postgres; then
      echo "PostgreSQL 镜像构建失败。首次构建需要下载 pg_search 安装包，请检查 PG_SEARCH_PACKAGE_URL 或先在可联网构建机执行 save middleware TAG。" >&2
      echo "目标部署机应使用 save 生成的离线部署包，不要在生产机临时构建 PostgreSQL 镜像。" >&2
      return 1
    fi
  fi
  deploy_ok "PostgreSQL 镜像可用"
  prepare_data_mount postgres /var/lib/postgresql/data "$data_dir" 0700 999:999 "$postgres_image" "$@"
}

# 启动已准备好的存储服务并等待健康检查。
# Args:
#   $1: Compose 服务名。
#   $2: 日志中的服务名称。
#   $@: 服务名和日志名称后的参数传给 Compose。
start_storage_service() {
  local service="$1" name="$2"
  shift 2
  deploy_step "启动 $name 并等待健康检查"
  compose_up "$@" up -d --pull never --no-build --wait --wait-timeout 180 "$service" || return
  deploy_ok "$name 已健康"
}

# 准备并部署单个 RustFS 服务。
# Args:
#   $1: 镜像来源。
deploy_rustfs() {
  deploy_stage "部署 RustFS 对象存储"
  ensure_application_network
  prepare_rustfs "$1"
  start_storage_service rustfs RustFS
}

# 准备并部署独立 Compose 项目中的 PostgreSQL。
# Args:
#   $1: 镜像来源。
deploy_postgres() {
  local -a postgres_compose=(-p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres)
  deploy_stage "部署 PostgreSQL 数据库"
  ensure_application_network
  prepare_postgres "$1" "${postgres_compose[@]}"
  start_storage_service postgres PostgreSQL "${postgres_compose[@]}"
}

# 顺序准备共享网络和挂载目录，再并行启动两个存储服务。
# Args:
#   $1: 镜像来源。
deploy_storage_services() {
  local rustfs_pid postgres_pid
  local -a postgres_compose=(-p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres)
  deploy_stage "准备 RustFS 和 PostgreSQL"
  ensure_application_network
  prepare_rustfs "$1"
  prepare_postgres "$1" "${postgres_compose[@]}"
  deploy_stage "并行启动 RustFS 和 PostgreSQL"
  start_storage_service rustfs RustFS &
  rustfs_pid=$!
  start_storage_service postgres PostgreSQL "${postgres_compose[@]}" &
  postgres_pid=$!
  wait_deploy_jobs "$rustfs_pid" "启动 RustFS" "$postgres_pid" "启动 PostgreSQL"
}

# 读取环境配置中的 GATEWAY_HTTPS_ENABLED，默认不启用 HTTPS。
# Args: 无。
gateway_https_enabled() {
  local value
  value="$(sed -n 's/^GATEWAY_HTTPS_ENABLED=//p' "$release_file" | tail -n1 | tr -d "\r")"
  case "${value,,}" in
    true|1|yes|on) return 0 ;;
    *) return 1 ;;
  esac
}

# 生成 OpenResty 的 TLS 监听片段；关闭 HTTPS 时写入空白片段。
# Args: 无。
prepare_gateway_tls_snippet() {
  local snippet_dir="$repo_dir/deploy/openresty"
  local snippet="$snippet_dir/https.listen.conf"
  if gateway_https_enabled; then
    deploy_step "生成 HTTPS 监听片段 $snippet"
    {
      echo "# 由 deploy/deploy.sh 生成，请勿手工修改。"
      echo "listen 443 ssl;"
      echo "ssl_certificate     /etc/openresty/certs/deepclaw.crt;"
      echo "ssl_certificate_key /etc/openresty/certs/deepclaw.key;"
      echo "ssl_protocols       TLSv1.2 TLSv1.3;"
      echo "ssl_session_cache   shared:SSL:10m;"
    } > "$snippet"
  else
    deploy_step "未启用 HTTPS（GATEWAY_HTTPS_ENABLED 默认 false），写入 HTTP-only 片段 $snippet"
    echo "# 由 deploy/deploy.sh 生成：当前环境未启用 HTTPS。" > "$snippet"
  fi
}

# 确认当前环境的后端健康，供网关启动前检查。
# Args: 无。
require_app() {
  local container health
  deploy_step "检查后端健康状态"
  container="$(compose ps --status running -q backend)"
  health=""
  if [[ -n "$container" ]]; then
    health="$(docker inspect --format '{{.State.Health.Status}}' "$container")"
  fi
  if [[ "$health" != healthy ]]; then
    echo "当前环境的 backend 未就绪，无法启动 OpenResty。请先部署 app 或使用整套部署。" >&2
    return 1
  fi
  deploy_ok "backend 健康"
}

# 确认当前环境已有健康的 RustFS。
# Args: 无。
require_rustfs() {
  local container
  deploy_step "检查 RustFS 健康状态"
  container="$(compose ps --status running -q rustfs)"
  if [[ -z "$container" ]] || [[ "$(docker inspect --format '{{.State.Health.Status}}' "$container")" != healthy ]]; then
    echo "当前环境的 RustFS 未就绪。请先部署 rustfs 或 middleware。" >&2
    return 1
  fi
  deploy_ok "RustFS 健康"
}

# 启动 OpenResty 并检查入口和后端连通性。
# Args:
#   $1: local 仅使用本地镜像，online 在镜像缺失时拉取。
deploy_gateway() {
  local gateway_image cert_dir log_dir
  local gateway_config="$repo_dir/deploy/openresty/deepclaw.conf"
  deploy_stage "部署 OpenResty 网关"
  require_app
  if [[ ! -f "$gateway_config" || ! -r "$gateway_config" ]]; then
    echo "无法读取网关配置 $gateway_config。" >&2
    return 1
  fi
  deploy_step "使用网关配置 $gateway_config"
  log_dir="$(host_mount_path "" logs/gateway)" || return
  deploy_step "准备网关日志目录 $log_dir"
  ensure_host_directory "$log_dir" 0750 || return
  prepare_gateway_tls_snippet || return
  cert_dir="$(host_mount_path GATEWAY_CERT_DIR certs)" || return
  if ! ensure_host_directory "$cert_dir" 0755; then
    echo "网关证书目录 $cert_dir 创建失败，请确认 GATEWAY_CERT_DIR 的父目录可写。" >&2
    return 1
  fi
  if gateway_https_enabled; then
    if [[ ! -f "$cert_dir/deepclaw.crt" || ! -f "$cert_dir/deepclaw.key" ]]; then
      echo "请在 $cert_dir 放置 deepclaw.crt 和 deepclaw.key，或在 $release_file 设置 GATEWAY_HTTPS_ENABLED=false 只用 HTTP。" >&2
      return 1
    fi
    deploy_ok "网关启用 HTTPS，证书目录 $cert_dir"
  else
    deploy_step "GATEWAY_HTTPS_ENABLED=false，网关只监听 HTTP"
  fi
  gateway_image="$(compose --profile gateway config --images gateway)"
  if [[ "$1" == local ]]; then
    deploy_step "检查部署包 OpenResty 镜像"
    docker image inspect "$gateway_image" >/dev/null
    deploy_ok "部署包 OpenResty 镜像可用"
  else
    prepare_image "$gateway_image"
  fi
  ensure_application_network
  deploy_step "启动 OpenResty 并等待健康检查"
  compose_up --profile gateway up -d --pull never --no-build --wait --wait-timeout 90 gateway
  deploy_ok "OpenResty 已健康"
}

# 启动全部基础服务。OpenResty 依赖健康的后端。
# Args:
#   $1: local 使用部署包镜像，online 在本地镜像缺失时构建或拉取。
deploy_middleware() {
  local source="$1" tag
  deploy_stage "部署全部基础服务"
  require_app
  deploy_storage_services "$source"
  deploy_gateway "$source"
  deploy_ok "全部基础服务部署完成"
  tag="$(common_release_tag \
    "$(compose config --images rustfs)" \
    "$(compose --profile postgres config --images postgres)" \
    "$(compose --profile gateway config --images gateway)" 2>/dev/null)" || tag=""
  if [[ -n "$tag" ]] && ! prune_old_middleware_images "$tag" ""; then
    echo "警告：旧中间件镜像清理未完成。" >&2
  fi
}

# 等待重启后的容器健康，兼容不支持 start --wait 的 Compose。
# Args:
#   $1: 最长等待秒数。
#   $@: 容器 ID。
wait_for_restarted_containers() {
  local deadline=$((SECONDS + $1)) container state health ready
  shift
  while true; do
    ready=true
    for container in "$@"; do
      read -r state health < <(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container") || return
      case "$state:$health" in
        running:healthy|running:none) ;;
        exited:*|dead:*|running:unhealthy)
          echo "容器 $container 重启失败（$state/$health）。" >&2
          return 1
          ;;
        *) ready=false ;;
      esac
    done
    [[ "$ready" != true ]] || return 0
    if (( SECONDS >= deadline )); then
      echo "重启后等待容器健康超时。" >&2
      return 1
    fi
    sleep 2
  done
}

# 输出应用启动失败时的容器状态、健康检查和最近日志。
# Args: 无。
report_app_startup_failure() {
  local container
  echo "应用健康检查失败，开始收集诊断信息。" >&2
  compose ps --all backend || true
  container="$(compose ps --all -q backend 2>/dev/null || true)"
  echo "===== backend 容器状态 =====" >&2
  if [[ -z "$container" ]]; then
    echo "未找到 backend 容器。" >&2
    return 0
  fi
  docker inspect \
    --format 'name={{.Name}} status={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} restarts={{.RestartCount}} exit={{.State.ExitCode}}' \
    "$container" >&2 || true
  if [[ "$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container" 2>/dev/null || true)" == unhealthy ]]; then
    docker inspect --format '{{json .State.Health}}' "$container" >&2 || true
  fi
  echo "===== backend 最近 200 行日志 =====" >&2
  docker logs --timestamps --tail 200 "$container" 2>&1 || true
}

# 启动后端应用并等待健康检查。
# Args: 无。
start_app() {
  deploy_stage "启动后端应用"
  deploy_step "强制重建 backend 容器（--force-recreate），服务可能短暂中断"
  if ! compose_up up -d --pull never --no-build --no-deps --force-recreate --wait --wait-timeout 300 backend; then
    report_app_startup_failure
    return 1
  fi
  deploy_ok "后端已健康"
}

# 启动单个 Compose 服务并等待健康检查。
# Args:
#   $1: 服务名。
start_service() {
  deploy_stage "部署单个服务 $1"
  if [[ "$1" == backend ]]; then
    prepare_backend_storage || return
  fi
  deploy_step "强制重建 $1 容器（--force-recreate）并等待健康检查，服务可能短暂中断"
  if ! compose_up up -d --pull never --no-build --no-deps --force-recreate --wait --wait-timeout 300 "$1"; then
    report_app_startup_failure
    return 1
  fi
  deploy_ok "$1 已健康"
}

# 从旧应用容器识别可回退的同一版本。
# Args:
#   $1: 后端镜像仓库。
previous_app_tag() {
  local backend_repo="$1" backend tag
  backend="$(compose ps --all --quiet backend)" || return
  [[ -n "$backend" ]] || return 0
  backend="$(docker inspect --format '{{.Config.Image}}' "$backend")" || return
  tag="${backend##*:}"
  if [[ "$backend" == "$backend_repo:$tag" ]]; then
    printf '%s\n' "$tag"
  fi
}

# 清理版本化发布镜像，保留当前版本和上一回退版本。
# Args:
#   $1: 当前发布版本。
#   $2: 指定回退版本，可为空。
#   $3: 镜像仓库，后续参数均为同一发布组的镜像仓库。
prune_old_release_images() {
  local current="$1" previous="$2"
  shift 2
  local version_pattern='^[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}\.[0-9]+$'
  local first=true repo tags common="" versions tag rollback="" image container_images
  local -a repositories=("$@")
  [[ "$current" =~ $version_pattern ]] || return 0
  [[ ${#repositories[@]} -gt 0 ]] || return 0

  for repo in "${repositories[@]}"; do
    tags="$(docker image ls --format '{{.Tag}}' "$repo" | grep -E "$version_pattern" | sort -V | uniq || true)" || return
    if [[ "$first" == true ]]; then
      common="$tags"
      first=false
    else
      common="$(comm -12 \
        <(printf '%s\n' "$common" | sed '/^$/d' | sort -V) \
        <(printf '%s\n' "$tags" | sed '/^$/d' | sort -V))" || return
    fi
  done
  grep -Fxq -- "$current" <<< "$common" || return 0
  versions="$(printf '%s\n' "$common" "$current" | sed '/^$/d' | sort -V | uniq)"

  if [[ "$previous" =~ $version_pattern && "$previous" != "$current" ]] &&
    grep -Fxq -- "$previous" <<< "$common"; then
    rollback="$previous"
  else
    while IFS= read -r tag; do
      [[ "$tag" != "$current" ]] || break
      if [[ "$tag" =~ $version_pattern ]] && grep -Fxq -- "$tag" <<< "$common"; then
        rollback="$tag"
      fi
    done <<< "$versions"
  fi
  [[ -n "$rollback" ]] || return 0
  deploy_step "保留当前版本 $current 和回退版本 $rollback 的发布镜像"
  container_images="$(docker ps --all --format '{{.Image}}')" || return

  while IFS= read -r tag; do
    [[ "$tag" != "$current" ]] || break
    [[ "$tag" != "$rollback" ]] || continue
    [[ "$tag" =~ $version_pattern ]] || continue
    for repo in "${repositories[@]}"; do
      image="$repo:$tag"
      docker image inspect "$image" >/dev/null 2>&1 || continue
      # 同一镜像常被多个版本标签引用，按容器实际引用的镜像名判断，避免旧别名被误判为在用。
      grep -Fxq -- "$image" <<< "$container_images" && continue
      if docker image rm "$image" >/dev/null; then
        deploy_step "已清理旧镜像 $image"
      else
        echo "警告：未能清理旧镜像 $image。" >&2
      fi
    done
  done <<< "$versions"
}

# 清理后端旧发布镜像，保留当前和回退版本。
# Args:
#   $1: 后端镜像仓库。
#   $2: 当前发布版本。
#   $3: 发布前部署的版本，可为空。
prune_old_app_images() {
  prune_old_release_images "$2" "$3" "$1"
}

# 清理 RustFS、PostgreSQL、OpenResty 的版本化发布别名。
# Args:
#   $1: 当前发布版本。
#   $2: 指定回退版本，可为空。
prune_old_middleware_images() {
  prune_old_release_images "$1" "${2:-}" \
    "$default_image_repository/rustfs" \
    "$default_image_repository/postgres" \
    "$default_image_repository/openresty"
}

# 解析多个镜像引用共同的版本标签；任一引用不是版本标签或彼此不一致时返回空。
# Args:
#   $@: 镜像引用。
common_release_tag() {
  local image tag="" candidate
  local version_pattern='^[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}\.[0-9]+$'
  for image in "$@"; do
    [[ "$image" == *:* && "$image" != *@* ]] || return 0
    candidate="${image##*:}"
    [[ "$candidate" =~ $version_pattern ]] || return 0
    if [[ -z "$tag" ]]; then
      tag="$candidate"
    elif [[ "$tag" != "$candidate" ]]; then
      return 0
    fi
  done
  printf '%s\n' "$tag"
}

# 根据 save 范围清理刚导出的版本化别名。
# Args:
#   $1: save 范围。
#   $2: 当前发布版本。
prune_saved_release_images() {
  local scope="$1" version="$2"
  case "$scope" in
    all)
      prune_old_app_images "$default_image_repository/backend" "$version" "" || return
      prune_old_middleware_images "$version" "" || return
      ;;
    app|backend)
      prune_old_app_images "$default_image_repository/backend" "$version" "" || return
      ;;
    middleware)
      prune_old_middleware_images "$version" "" || return
      ;;
    rustfs|postgres)
      prune_old_release_images "$version" "" "$default_image_repository/$scope" || return
      ;;
    gateway)
      prune_old_release_images "$version" "" "$default_image_repository/openresty" || return
      ;;
  esac
}

# 准备应用镜像，迁移数据库并等待后端通过健康检查。
# Args:
#   $1: all 或 app，决定是否启动全部基础服务。
#   $2: local 使用本地应用镜像，online 拉取固定摘要的镜像。
#   $3: local 使用部署包基础镜像，online 在镜像缺失时构建或拉取。
deploy_release() {
  local scope="$1" app_source="$2" middleware_source="$3"
  local image running backend_repo="" current_tag="" previous_tag=""
  local -a running_services
  deploy_stage "准备应用发布，范围 $scope"
  image="$(BACKEND_IMAGE= compose config --images backend)"
  if [[ -z "$image" ]]; then
    echo "生产配置须指定后端镜像。" >&2
    return 2
  fi

  deploy_step "检查应用镜像 $image"
  if [[ "$app_source" == local ]]; then
    docker image inspect "$image" >/dev/null
    deploy_ok "本地应用镜像可用"
  else
    if [[ ! "$image" =~ @sha256:[0-9a-f]{64}$ ]]; then
      echo "发布镜像必须引用固定的 sha256 摘要。" >&2
      return 2
    fi
    deploy_step "拉取固定摘要的应用镜像"
    compose pull backend
    deploy_ok "应用镜像拉取完成"
  fi

  prepare_backend_storage || return
  if [[ "$scope" == all ]]; then
    deploy_storage_services "$middleware_source"
  else
    require_rustfs
  fi
  deploy_stage "停止旧应用容器"
  if [[ -n "${BACKEND_IMAGE:-}" ]]; then
    if [[ "$BACKEND_IMAGE" == *@* ]]; then
      backend_repo="${BACKEND_IMAGE%@*}"
      backend_repo="${backend_repo%:*}"
      current_tag="${RELEASE_TAG:-}"
    else
      backend_repo="${BACKEND_IMAGE%:*}"
      current_tag="${BACKEND_IMAGE##*:}"
    fi
    if [[ -n "$current_tag" ]] && ! previous_tag="$(previous_app_tag "$backend_repo")"; then
      echo "警告：无法确认上一版容器，本次跳过镜像清理。" >&2
      current_tag=""
    fi
  fi
  running="$(compose ps --status running --services backend)"
  if [[ -n "$running" ]]; then
    deploy_step "迁移前停止旧 backend，服务将短暂中断"
    compose stop backend
    deploy_ok "旧应用容器已停止"
  else
    deploy_ok "没有需要停止的旧应用容器"
  fi

  deploy_stage "执行数据库迁移"
  deploy_step "运行 deepclaw.web_backend.postgres_migrate"
  if ! compose run --rm --no-deps migrate; then
    if [[ -n "$running" ]]; then
      mapfile -t running_services <<< "$running"
      compose start "${running_services[@]}" || true
    fi
    echo "数据库迁移失败，已停止本次发布。请检查迁移日志和原服务状态。" >&2
    return 1
  fi
  deploy_ok "数据库迁移完成"

  if ! start_app; then
    echo "迁移已提交，应用未通过健康检查。请检查日志并按发布文档处理回退。" >&2
    return 1
  fi
  deploy_ok "后端已通过健康检查"
  if [[ "$scope" == all ]]; then
    deploy_gateway "$middleware_source"
    deploy_ok "全部基础服务已通过健康检查"
  fi
  if [[ -n "$current_tag" ]] && ! prune_old_app_images "$backend_repo" "$current_tag" "$previous_tag"; then
    echo "警告：旧镜像清理未完成，应用发布已成功。" >&2
  fi
  if [[ "$scope" == all ]] && ! prune_old_middleware_images "$current_tag" ""; then
    echo "警告：旧中间件镜像清理未完成，应用发布已成功。" >&2
  fi
}

# 设置后端镜像标签。参数为版本与镜像名前缀。
set_image_tag() {
  local version="$1" image_repository="${2%/}"
  require_tag "$version"
  [[ -n "$image_repository" ]] || { usage >&2; exit 2; }
  backend_tag="$image_repository/backend:$version"
}

# 构建已设置标签的后端镜像。
# Args: 无。
build_backend_image() {
  deploy_stage "构建后端镜像"
  if [[ ! -f "$repo_dir/frontend/out/index.html" ]]; then
    echo "请先在 frontend 目录执行 pnpm build，生成 frontend/out。" >&2
    exit 2
  fi
  deploy_step "构建后端镜像 $backend_tag"
  docker build -t "$backend_tag" "$repo_dir" || return
  deploy_ok "后端镜像构建完成"
}

# 准备离线包的基础镜像并登记发布标签。
# Args:
#   $1: Compose 服务名。
#   $2: 离线包中的镜像标签。
save_middleware_image() {
  local service="$1" tag="$2" image
  local -a options=()
  if [[ "$service" == rustfs ]]; then
    image="$(compose config --images rustfs)" || return
  else
    options=(--profile "$service")
    image="$(compose "${options[@]}" config --images "$service")" || return
  fi
  if [[ "$service" == postgres ]]; then
    if ! docker image inspect "$image" >/dev/null 2>&1; then
      compose "${options[@]}" build postgres || return
    fi
  else
    prepare_image "$image" || return
  fi
  # Docker 归档通过标签恢复镜像，固定摘要的镜像也需要打上发布标签。
  docker image tag "$image" "$tag"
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

save_environment=dev
if [[ "${1:-}" =~ ^(local|dev|test|pro)$ && "${2:-}" == save ]]; then
  save_environment="$1"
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
    build_config_env="${BUILD_CONFIG_ENV:-pro}"
    case "$build_config_env" in
      local|dev|test|pro) ;;
      *) echo "BUILD_CONFIG_ENV 必须是 local、dev、test 或 pro。" >&2; exit 2 ;;
    esac
    release_file="$repo_dir/deploy/environments/$build_config_env/config.env"
    [[ -f "$release_file" ]] || { echo "构建配置不存在 $release_file。" >&2; exit 2; }
    set_image_tag "$2" "${3-$default_image_repository}"
    build_backend_image
    if [[ "$1" == publish ]]; then
      docker push "$backend_tag"
      echo "镜像已发布。部署时使用 bash deploy/deploy.sh pro deploy $2。"
    else
      printf '本地镜像已构建\n  %s\n' "$backend_tag"
    fi
    if ! prune_old_app_images "${backend_tag%:*}" "$2" ""; then
      echo "警告：旧镜像清理未完成，镜像已就绪。" >&2
    fi
    exit 0
    ;;
  save)
    shift
    scope=all
    case "${1:-}" in
      all|app|backend|middleware|rustfs|postgres|gateway) scope="$1"; shift ;;
    esac
    [[ $# -le 2 && ( "$scope" == all || "$scope" == app || $# -le 1 ) ]] || { usage >&2; exit 2; }
    version="${1:-}"
    require_tag "$version"
    package_name="deepclaw-$version"
    if [[ "$scope" != all ]]; then
      package_name="deepclaw-$scope-$version"
    fi
    packaged_images=()
    release_file="$repo_dir/deploy/environments/$save_environment/config.env"
    if [[ "$scope" == all || "$scope" == app ]]; then
      set_image_tag "$version" "${2-$default_image_repository}"
      docker image inspect "$backend_tag" >/dev/null
      packaged_images+=("$backend_tag")
    fi
    case "$scope" in
      all|middleware) middleware_services=(rustfs postgres gateway) ;;
      rustfs|postgres|gateway) middleware_services=("$scope") ;;
      *) middleware_services=() ;;
    esac
    if [[ -n "${middleware_services[0]:-}" ]]; then
      deploy_stage "准备离线部署包的基础镜像"
      image_jobs=()
      for service in "${middleware_services[@]}"; do
        image_name="$service"
        if [[ "$service" == gateway ]]; then
          image_name=openresty
        fi
        image_tag="$default_image_repository/$image_name:$version"
        save_middleware_image "$service" "$image_tag" &
        image_jobs+=("$!" "准备 $service 镜像")
        packaged_images+=("$image_tag")
      done
      wait_deploy_jobs "${image_jobs[@]}"
    fi
    archive_dir="$repo_dir/images"
    archive="$archive_dir/$package_name.tar"
    mkdir -p "$archive_dir"
    staging="$(mktemp -d "$archive_dir/.export.XXXXXXXX")"
    # 删除本次创建的临时 staging 目录，保留最终归档。
    trap 'rm -rf -- "$staging"' EXIT
    package="$staging/$package_name"
    mkdir -p "$package/deploy/environments" "$package/docs"
    cp "$repo_dir/deploy/deploy.sh" "$package/deploy/"
    cp "$repo_dir/deploy/docker-compose.app.yml" "$repo_dir/deploy/docker-compose.middleware.yml" "$package/deploy/"
    cp -R "$repo_dir/deploy/postgresql" "$package/deploy/"
    mkdir -p "$package/deploy/openresty"
    cp "$repo_dir/deploy/openresty/deepclaw.conf" "$package/deploy/openresty/"
    cp "$repo_dir/docs/生产发布与数据库迁移.md" "$package/docs/"
    for target in local dev test pro; do
      source_dir="$repo_dir/deploy/environments/$target"
      target_dir="$package/deploy/environments/$target"
      mkdir -p "$target_dir"
      cp "$source_dir/config.env" "$source_dir/backend.env" "$target_dir/"
      if [[ -f "$source_dir/docker-compose.override.yml" ]]; then
        cp "$source_dir/docker-compose.override.yml" "$target_dir/"
      fi
    done
    printf '%s\n' "${packaged_images[@]}" > "$package/release-images.txt"
    docker image save "${packaged_images[@]}" > "$package/images.tar"
    tar -cf "$staging/package.tar" -C "$staging" "${package##*/}"
    mv -f -- "$staging/package.tar" "$archive"
    if ! prune_saved_release_images "$scope" "$version"; then
      echo "警告：部署包已生成，但旧发布镜像清理未完成。" >&2
    fi
    printf '部署包已导出至 %s\n' "$archive"
    exit 0
    ;;
  local|dev|test|pro)
    shift
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

environment_dir="deploy/environments/$environment"
release_file="$repo_dir/$environment_dir/config.env"
if [[ "$environment" == dev || "$environment" == local ]]; then
  release_file="${DEV_ENV_FILE:-$release_file}"
else
  release_file="${RELEASE_ENV_FILE:-$release_file}"
fi
export DEFAULT_BACKEND_ENV_FILE="$environment_dir/backend.env"
override="$repo_dir/$environment_dir/docker-compose.override.yml"
if [[ -f "$override" ]]; then
  compose_files+=(-f "$override")
fi

if [[ ! -f "$release_file" ]]; then
  echo "配置文件不存在 $release_file。" >&2
  exit 2
fi

action="${1:-}"
data_action=""
if [[ "$action" == deploy || "$action" == deploy-local ]]; then
  case "${2:-}" in
    --migrate-data|--fresh-data)
      data_action="${2#--}"
      data_action="${data_action%-data}"
      shift 2
      set -- "$action" "$@"
      ;;
  esac
  if [[ "${*}" =~ (^|[[:space:]])--(migrate|fresh)-data($|[[:space:]]) ]]; then
    echo "请在 $action 之后、部署范围或 TAG 之前指定一次 --migrate-data 或 --fresh-data。" >&2
    exit 2
  fi
fi
case "$action" in
  deploy)
    shift
    deploy_stage "加载部署配置"
    deploy_step "部署环境 $environment"
    deploy_step "配置文件 $release_file"
    deploy_ok "部署配置加载完成"
    scope=all
    case "${1:-}" in
      app|backend|middleware|rustfs|postgres|gateway) scope="$1"; shift ;;
    esac
    [[ "$scope" != backend ]] || scope=app
    [[ $# -le 1 && ( "$scope" == all || "$scope" == app || $# -eq 0 ) ]] || { usage >&2; exit 2; }
    if [[ $# -eq 1 ]]; then
      require_tag "$1"
    fi
    acquire_deploy_lock
    packaged_release_tag=""
    if [[ -f "$repo_dir/release-images.txt" ]]; then
      deploy_stage "加载离线部署包"
      deploy_step "读取 release-images.txt"
      declare -A packaged_images=()
      while IFS= read -r image; do
        image="${image%$'\r'}"
        image_name="${image##*/}"
        service="${image_name%:*}"
        case "$service" in
          backend|rustfs|postgres|openresty)
            if [[ "$image_name" == "$service" || -z "${image_name##*:}" || -n "${packaged_images[$service]:-}" ]]; then
              echo "部署包镜像清单存在无效或重复的 $service 镜像。" >&2
              exit 2
            fi
            packaged_images[$service]="$image"
            ;;
          *)
            echo "部署包镜像清单包含无法识别的镜像 $image。" >&2
            exit 2
            ;;
        esac
      done < "$repo_dir/release-images.txt"

      if [[ "${1:-}" == "" && "$scope" == all && -z "${packaged_images[backend]:-}" ]]; then
        if [[ -n "${packaged_images[rustfs]:-}" && -n "${packaged_images[postgres]:-}" && -n "${packaged_images[openresty]:-}" ]]; then
          scope=middleware
        elif [[ -n "${packaged_images[rustfs]:-}" && -z "${packaged_images[postgres]:-}" && -z "${packaged_images[openresty]:-}" ]]; then
          scope=rustfs
        elif [[ -z "${packaged_images[rustfs]:-}" && -n "${packaged_images[postgres]:-}" && -z "${packaged_images[openresty]:-}" ]]; then
          scope=postgres
        elif [[ -z "${packaged_images[rustfs]:-}" && -z "${packaged_images[postgres]:-}" && -n "${packaged_images[openresty]:-}" ]]; then
          scope=gateway
        else
          echo "部署包的基础服务镜像组合无法唯一确定部署范围，请显式指定范围。" >&2
          exit 2
        fi
      elif [[ "$scope" == all && -z "${packaged_images[rustfs]:-}" && -n "${packaged_images[backend]:-}" ]]; then
        scope=app
      fi

      case "$scope" in
        all) required_images=(backend rustfs postgres openresty) ;;
        app) required_images=(backend) ;;
        middleware) required_images=(rustfs postgres openresty) ;;
        rustfs) required_images=(rustfs) ;;
        postgres) required_images=(postgres) ;;
        gateway) required_images=(openresty) ;;
      esac
      for service in "${required_images[@]}"; do
        if [[ -z "${packaged_images[$service]:-}" ]]; then
          echo "部署包缺少 $service 镜像，无法执行 deploy $scope。" >&2
          exit 2
        fi
        service_tag="${packaged_images[$service]##*:}"
        if [[ -z "$packaged_release_tag" ]]; then
          packaged_release_tag="$service_tag"
        elif [[ "$packaged_release_tag" != "$service_tag" ]]; then
          echo "部署包内镜像版本不一致，无法执行清理。" >&2
          exit 2
        fi
      done
      if [[ ! -f "$repo_dir/images.tar" ]]; then
        echo "部署包缺少 images.tar。" >&2
        exit 2
      fi
      if [[ "$scope" == gateway || "$scope" == postgres || "$scope" == rustfs ]]; then
        [[ $# -eq 0 ]] || { usage >&2; exit 2; }
        deploy_step "导入 images.tar"
        docker image load --input "$repo_dir/images.tar"
        deploy_ok "离线镜像导入完成"
        if [[ "$scope" == gateway ]]; then
          export GATEWAY_IMAGE="${packaged_images[openresty]}"
          deploy_gateway local
        elif [[ "$scope" == postgres ]]; then
          export POSTGRES_IMAGE="${packaged_images[postgres]}"
          deploy_postgres local
        else
          export RUSTFS_IMAGE="${packaged_images[rustfs]}"
          deploy_rustfs local
        fi
        if ! prune_saved_release_images "$scope" "$packaged_release_tag"; then
          echo "警告：部署成功，但旧发布镜像清理未完成。" >&2
        fi
        exit 0
      fi
      if [[ "$scope" == all || "$scope" == app ]]; then
        if [[ $# -eq 0 && "$environment" != dev && "$environment" != local ]]; then
          echo "$environment 部署应用时必须指定 TAG。" >&2
          exit 2
        fi
        if [[ $# -eq 1 && "${packaged_images[backend]##*:}" != "$1" ]]; then
          echo "TAG $1 与部署包内的后端镜像标签不一致。" >&2
          exit 2
        fi
        export BACKEND_IMAGE="${packaged_images[backend]}"
      fi
      if [[ "$scope" == all || "$scope" == middleware || "$scope" == rustfs ]]; then
        export RUSTFS_IMAGE="${packaged_images[rustfs]}"
      fi
      if [[ "$scope" == all || "$scope" == middleware || "$scope" == postgres ]]; then
        export POSTGRES_IMAGE="${packaged_images[postgres]}"
      fi
      if [[ "$scope" == all || "$scope" == middleware || "$scope" == gateway ]]; then
        export GATEWAY_IMAGE="${packaged_images[openresty]}"
      fi
      compose config --quiet
      docker image load --input "$repo_dir/images.tar"
      if [[ "$scope" == middleware ]]; then
        deploy_middleware local
        if ! prune_saved_release_images middleware "$packaged_release_tag"; then
          echo "警告：中间件部署成功，但旧发布镜像清理未完成。" >&2
        fi
      else
        deploy_release "$scope" local local
        if [[ "$scope" == all ]] && ! prune_saved_release_images middleware "$packaged_release_tag"; then
          echo "警告：应用发布成功，但旧中间件镜像清理未完成。" >&2
        fi
      fi
      exit 0
    fi
    if [[ "$scope" == rustfs ]]; then
      deploy_rustfs online
      exit 0
    fi
    if [[ "$scope" == postgres ]]; then
      deploy_postgres online
      exit 0
    fi
    if [[ "$scope" == middleware ]]; then
      deploy_middleware online
      exit 0
    fi
    if [[ "$scope" == gateway ]]; then
      deploy_gateway online
      exit 0
    fi
    if [[ ( "$environment" == dev || "$environment" == local ) && "$scope" == app ]]; then
      set_image_tag "${1-dev}" "$default_image_repository"
      export BACKEND_IMAGE="$backend_tag"
      if [[ $# -eq 0 ]]; then
        build_backend_image
      elif ! docker image inspect "$backend_tag" >/dev/null; then
        echo "请先运行 bash deploy/deploy.sh build $1 构建本地镜像。" >&2
        exit 1
      fi
      compose config --quiet
      start_service backend
      DEPLOY_FINISHED=1
      printf '\n[%s] 部署完成，总耗时 %ss\n' "$(date +%H:%M:%S)" "$(( $(date +%s) - DEPLOY_STARTED_AT ))"
      exit 0
    fi
    if [[ "$environment" == dev || "$environment" == local ]]; then
      set_image_tag "${1-dev}" "$default_image_repository"
      export BACKEND_IMAGE="$backend_tag"
      compose config --quiet
      if [[ "$scope" == app ]]; then
        require_rustfs
      fi
      if [[ $# -eq 0 ]]; then
        build_backend_image
      elif ! docker image inspect "$backend_tag" >/dev/null; then
        echo "请先运行 bash deploy/deploy.sh build $1 构建本地镜像。" >&2
        exit 1
      fi
      deploy_release "$scope" local online
      DEPLOY_FINISHED=1
      printf '\n[%s] 部署完成，总耗时 %ss\n' "$(date +%H:%M:%S)" "$(( $(date +%s) - DEPLOY_STARTED_AT ))"
      exit 0
    fi
    if [[ $# -eq 0 ]]; then
      echo "$environment 部署应用时必须指定 TAG。" >&2
      exit 2
    fi
    export RELEASE_TAG="$1"
    images="$(BACKEND_IMAGE= compose config --images backend)"
    backend_tag=""
    while IFS= read -r image; do
      case "$image" in
        */backend:"$RELEASE_TAG") backend_tag="$image" ;;
      esac
    done <<< "$images"
    if [[ -z "$backend_tag" || "$backend_tag" == deepclaw/* ]]; then
      echo "请在发布配置中填写 IMAGE_REPOSITORY。" >&2
      exit 2
    fi
    BACKEND_IMAGE="$(pin_image "$backend_tag")"
    export BACKEND_IMAGE
    deploy_release "$scope" online online
    exit 0
    ;;
  deploy-local)
    shift
    scope=all
    if [[ "${1:-}" == app ]]; then
      scope=app
      shift
    fi
    [[ "$environment" != dev && "$environment" != local && $# -ge 1 && $# -le 2 ]] || { usage >&2; exit 2; }
    set_image_tag "$1" "${2-$default_image_repository}"
    export BACKEND_IMAGE="$backend_tag"
    acquire_deploy_lock
    deploy_release "$scope" local online
    exit 0
    ;;
  ps|restart|down)
    if [[ "$action" == restart ]]; then
      [[ $# -eq 1 || ( $# -eq 2 && "$2" =~ ^(backend|rustfs|postgres|gateway)$ ) ]] || { usage >&2; exit 2; }
    else
      [[ $# -eq 1 || ( $# -eq 2 && "$2" == gateway ) ]] || { usage >&2; exit 2; }
    fi
    ;;
  db-check)
    [[ $# -eq 1 ]] || { usage >&2; exit 2; }
    ;;
  logs)
    shift
    compose --profile gateway logs --tail=200 "$@"
    exit
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

case "$action" in
  ps)
    printf '应用、RustFS 与网关\n'
    compose --profile gateway ps --all "${@:2}"
    printf '\nPostgreSQL\n'
    compose -p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres ps --all "${@:2}"
    ;;
  db-check)
    compose exec -T backend python -c \
      'from deepclaw.web_backend.postgres_migrate import check_postgres_version; check_postgres_version(); print("数据库版本匹配。")'
    ;;
  restart|down)
    if [[ "$environment" != dev && "$environment" != local || "${2:-}" == gateway ]]; then
      acquire_deploy_lock
    fi
    service="${2:-}"
    if [[ "$action" == restart ]]; then
      restart_compose=()
      restart_containers=()
      restart_services=("$service")
      restart_timeout=180
      case "$service" in
        postgres) restart_compose=(-p "${COMPOSE_PROJECT_NAME:-deepclaw-$environment}-db" --profile postgres) ;;
        gateway) restart_compose=(--profile gateway); restart_timeout=90 ;;
        "") restart_services=(backend) ;;
      esac
      for restart_service in "${restart_services[@]}"; do
        ids="$(compose ${restart_compose[@]+"${restart_compose[@]}"} ps --all --quiet "$restart_service")"
        if [[ -z "$ids" ]]; then
          echo "未找到 $restart_service 的容器，请先部署该服务。" >&2
          exit 1
        fi
        mapfile -t service_containers <<< "$ids"
        restart_containers+=("${service_containers[@]}")
      done
      compose ${restart_compose[@]+"${restart_compose[@]}"} restart "${restart_services[@]}"
      wait_for_restarted_containers "$restart_timeout" "${restart_containers[@]}"
    elif [[ "$service" == gateway ]]; then
      compose --profile gateway rm --stop --force gateway
    else
      compose --profile gateway down
    fi
    ;;
esac
