#!/usr/bin/env bash
# No repository or branch name from a PR is evaluated as shell code.
set -euo pipefail
[[ "$GITHUB_EVENT_NAME" == pull_request && "$GITHUB_BASE_REF" == main ]]
[[ "$PARTICIPANT_ID" =~ ^P47$ ]]
[[ "${GITHUB_REPOSITORY#*/}" == "sales-analytics-dbt-${PARTICIPANT_ID,,}" ]]
[[ "$GITHUB_REPOSITORY" == "$PR_REPOSITORY" && "$PR_NUMBER" =~ ^[0-9]+$ ]]
[[ "$GITHUB_HEAD_REF" == "feature/sales-${PARTICIPANT_ID,,}" ]]
[[ "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]
[[ "$(git rev-parse HEAD^1)" == "$PR_BASE" && "$(git rev-parse HEAD^2)" == "$PR_HEAD" ]]
current=$(gh api "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER" --jq '[.state,.base.ref,.base.sha,.head.sha] | join(" ")')
if [[ "$current" != "open main $PR_BASE $PR_HEAD" ]]; then
  echo 'PR or base has changed. Check the latest commit and run again.' >&2
  exit 1
fi
echo "PR $PR_NUMBER | run ${GITHUB_RUN_ID:-local}/${GITHUB_RUN_ATTEMPT:-local}"
echo "PR base SHA: $PR_BASE"
echo "PR head SHA: $PR_HEAD"
echo "Tested merge SHA: $GITHUB_SHA"

if [[ "${1:-}" == seal ]]; then
  [[ -n "$ACCOUNT_BEFORE" && "$ACCOUNT_BEFORE" == "${SNOWFLAKE_ACCOUNT^^}" && "$ACCOUNT_AFTER" == "$ACCOUNT_BEFORE" ]]
  digest=$(printf '%s' "$GITHUB_REPOSITORY_ID|$PARTICIPANT_ID|$ACCOUNT_AFTER|$GITHUB_SHA|$GITHUB_RUN_ID/$GITHUB_RUN_ATTEMPT" | sha256sum)
  echo "session=${digest%% *}" >> "$GITHUB_OUTPUT"
fi
