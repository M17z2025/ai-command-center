#!/usr/bin/env bash
# Isolated Qwen Code pilot for Sigma issue #135. Run on Leaseweb only.
# No repository mounts, no production credentials, no paid inference.
set -euo pipefail
image='ghcr.io/qwenlm/qwen-code@sha256:c5e097e2b73b3bff71077668ee42d79f10506aabe2e884fdaec936f69bd62df0'
mode="${1:-smoke}"
model="${2:-qwen3-coder:30b}"
case "$model" in
  qwen3-coder:30b|sigma-worker-qwen3-16k:latest) ;;
  *) echo "Model not approved for local pilot" >&2; exit 2 ;;
esac
case "$mode" in
  version)
    exec docker run --rm --network none --cap-drop ALL \
      --security-opt no-new-privileges --user 1000:1000 \
      --entrypoint qwen "$image" --version
    ;;
  smoke)
    prompt='Reply with only SIGMA_QWEN_OK.'
    ;;
  review)
    # Supply only curated, non-secret input; do not mount a repository.
    prompt="$(head -c 12000)"
    [[ -n "$prompt" ]] || { echo 'Review input is required' >&2; exit 2; }
    ;;
  *)
    echo 'Usage: bash scripts/sigma_qwen_code_pilot.sh {version|smoke|review} [approved-local-model]' >&2
    exit 2
    ;;
esac
output=$(docker run --rm --network sigma-stack_sigma-private \
  --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 \
  --memory 1g --cpus 1 --pids-limit 128 --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,size=128m,mode=1777 \
  -e HOME=/tmp -e QWEN_CODE_SAFE_MODE=true -e QWEN_TELEMETRY_ENABLED=false \
  -w /tmp --entrypoint qwen "$image" \
  --auth-type openai --openai-base-url http://ollama:11434/v1 \
  --openai-api-key ollama --model "$model" \
  --approval-mode default --max-tool-calls 0 --max-wall-time 300 \
  --exclude-tools agent shell write edit run_shell_command write_file replace \
    enter_plan_mode exit_plan_mode todo_write tool_search tool_call web_fetch \
    get_goal update_goal read_mcp_resource list_agents task_stop send_message \
    skill read_file manage_memory search_memory zoom_image grep_search \
    report_findings enter_worktree exit_worktree record_artifact cron_create \
    cron_list cron_delete loop_wakeup glob execute \
  --system-prompt "Return the requested code or review using only the supplied text. No tools exist in this session." \
  --output-format text -p "$prompt")
if [[ "$mode" == smoke && "$output" != SIGMA_QWEN_OK ]]; then
  echo "Qwen Code smoke test failed: unexpected response" >&2
  exit 1
fi
if [[ -z "${output//[[:space:]]/}" ]]; then
  echo "Qwen Code returned an empty response" >&2
  exit 1
fi
printf '%s\n' "$output"
