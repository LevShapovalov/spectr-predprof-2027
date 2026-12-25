#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
model=${FESTIVAL_AGENT_MODEL:-opencode/deepseek-v4.1-flash-free}
case "$model" in
  opencode/beam-free|opencode/deepseek-v4.1-flash-free|opencode/flint-40b-free|opencode/glm-5.3-flash-free|opencode/iceman-free|opencode/inkling-2-small-free|opencode/longcat-2.5-free|opencode/mimo-v2.6-flash-free|opencode/minimax-m3.1-flash-free|opencode/nemotron-3.5-lightning-free|opencode/nemotron-3.5-super-vl-free) ;;
  *) echo "Модель отсутствует в списке кейса: $model" >&2; exit 2 ;;
esac
project="$PWD"
stage="$(mktemp -d "${TMPDIR:-/tmp}/spectr-agent.XXXXXXXX")"
trap 'rm -rf -- "$stage"' EXIT

git init --quiet --template= "$stage"
git -C "$stage" -c user.name="Spectr installer" -c user.email=installer@example.test \
  -c core.hooksPath=/dev/null -c commit.gpgSign=false commit --quiet --allow-empty \
  -m "Isolated OpenCode workspace"


mkdir -p "$stage/templates" "$stage/tests" "$stage/agent" "$stage/.opencode/skills/festival-install"
cp app.py schema.sql scheduler.py "$stage/"
cp agent/{collect.py,contract.md,opencode.json,prompt.txt} "$stage/agent/"
cp tests/test_festival.py "$stage/tests/"
cp .opencode/skills/festival-install/SKILL.md "$stage/.opencode/skills/festival-install/"
for path in templates/*.html; do
  if [[ "$path" != templates/schedule.html && "$path" != templates/unplaced.html ]]; then
    cp "$path" "$stage/templates/"
  fi
done

(
  cd "$stage"
  instruction="$(cat agent/prompt.txt .opencode/skills/festival-install/SKILL.md)"
  retry_available=true

  model_batch() {
    local contract="$1"
    local guidance="$2"
    shift 2
    local prompt
    printf -v prompt '%s\nRequested paths: %s\n%s\n%s' "$instruction" "$*" "$contract" "$guidance"
    echo "OpenCode готовит $*: $model"
    if ! OPENCODE_CONFIG="$stage/agent/opencode.json" OPENCODE_DISABLE_AUTOUPDATE=1 \
      opencode run --pure --agent spectr-writer --model "$model" "$prompt" </dev/null > response.txt; then
      echo "Вызов OpenCode завершился ошибкой." >&2
      return 2
    fi
    "$project/.venv/bin/python" agent/collect.py response.txt "$@"
  }

  generate_group() {
    local contract="$1"
    shift
    local status
    if model_batch "$contract" "" "$@"; then
      return 0
    else
      status=$?
    fi
    if [[ "$status" != 1 || "$retry_available" != true ]]; then
      return "$status"
    fi
    retry_available=false
    echo "OpenCode повторит запрос: ответ не прошёл проверку формата."
    model_batch "$contract" "Return only complete, valid source blocks for every requested path. Match the markers exactly." "$@"
  }

  verify_generated() {
    local status=0
    "$project/.venv/bin/python" -m unittest discover -s tests -v > verification.log 2>&1 || status=$?
    cat verification.log
    return "$status"
  }

  backend="$(sed '/^## templates\/schedule.html/,$d' agent/contract.md; cat schema.sql)"
  frontend="$(sed -n '/^## templates\/schedule.html/,$p' agent/contract.md)"
  generate_group "$backend" conflicts.py demo_data.py
  generate_group "$frontend" templates/schedule.html templates/unplaced.html
  if ! verify_generated; then
    if [[ "$retry_available" != true ]]; then
      exit 1
    fi
    failing="$(sed -nE 's/^(FAIL|ERROR): (test_[[:alnum:]_]+)( .*)?$/\2/p' verification.log | sort -u)"
    guidance="The previous generated files failed the installer tests. Read tests/test_festival.py and correct the relevant behavior. Failing test names: ${failing:-test discovery}. Return complete replacement blocks for the requested paths only."
    echo "OpenCode исправит код и повторит проверку тестами."
    model_batch "$backend" "$guidance" conflicts.py demo_data.py
    model_batch "$frontend" "$guidance" templates/schedule.html templates/unplaced.html
    verify_generated
  fi
)

install -m 644 "$stage/conflicts.py" "$stage/demo_data.py" "$project/"
install -m 644 "$stage/templates/schedule.html" "$stage/templates/unplaced.html" "$project/templates/"
