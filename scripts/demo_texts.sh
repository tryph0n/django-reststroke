# shellcheck shell=bash
# Sourced by demo_replay.sh, demo_inspector.sh and demo_sign_in.sh: the language
# of the running demo and the texts that these scripts read from it. It is the
# one table of these texts for the three scripts; the same texts are in the
# code of the demo (gate_outcomes.py, scripted_agent/script.py,
# demo_tools/server.py) and in its French catalog. The language is the one that
# the web service reads (DEMO_LANGUAGE, French when absent or empty), asked to
# demo/demo_language.py, so a value from the shell or from the env file gives
# the same answer as for the demo, and an unknown value stops the script.
#
# After load_demo_texts, these are set:
#   step_pattern   grep pattern of the log lines that the scripts compare
#   refusal        start of the line of a refusal of the gate
#   credit_note    start of the answer of the tool billing_issue_credit_note
#   credit_reason  a reason to send with a credit note, in the language
# and the function step_line <n> <tool> <outcome> [reason] gives one log line.

load_demo_texts() {
  demo_language="$(docker compose exec -T web python -c \
    'from demo_language import language_or_exit; print(language_or_exit())')" ||
    {
      echo "Cannot read the language of the demo: is the web service up?" >&2
      return 1
    }
  demo_language="${demo_language//[[:space:]]/}"
  case "$demo_language" in
    fr)
      step_pattern='^Étape .*\|^Refus de la passerelle'
      refusal="Refus de la passerelle"
      credit_note="Avoir n°"
      credit_reason="Retard de livraison de dix jours."
      ;;
    en)
      step_pattern='^Step .*\|^Gate refusal'
      refusal="Gate refusal"
      credit_note="Credit note no."
      credit_reason="Delivery ten days late."
      ;;
    *)
      echo "Unknown language of the demo: '${demo_language}'" >&2
      return 1
      ;;
  esac
}

# step_line <n> <tool> <outcome> [reason]
step_line() {
  local reason="${4-}"
  if [ "$demo_language" = fr ]; then
    printf 'Étape %s, outil %s : %s' "$1" "$2" "$3"
    [ -z "$reason" ] || printf ', motif : %s' "$reason"
  else
    printf 'Step %s, tool %s: %s' "$1" "$2" "$3"
    [ -z "$reason" ] || printf ', reason: %s' "$reason"
  fi
  printf '\n'
}
