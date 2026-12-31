# Guarantees mapped to OWASP, NIST, the AI Act and the GDPR

This page is for a lead developer and for a security or risk reviewer. It maps each guarantee of reststroke to the test that proves it, the guidance that it serves and what the {term}`host` still does. The guidance is the OWASP and NIST lists, the EU AI Act, the GDPR, and the advice of Microsoft and IBM on human oversight.

reststroke is a component and makes no claim of conformity to any of them. The host is the controller in the sense of the GDPR, and the provider or the deployer in the sense of the AI Act.

The limits that depend on the host are in the [security model](security-model.md).

## The trust boundaries

The diagram answers two questions for one tool call in {term}`key mode`: who holds which key, and what crosses from one part to another.

```{figure} ../diagrams/trust-boundaries.drawio.png
:width: 100%
:alt: Data flow diagram of one tool call, with the keys that each part holds and the trust boundaries between the parts.

The trust boundaries in key mode: each outer box is one.

1. The agent program names the requester with no proof, and this requester must be in the list of the agent.
2. The gate sends its own key, and the agent key for reststroke to check.
3. A person who may decide accepts or refuses a call that waits.
4. Just before this arrow, the gate asks reststroke again. The tool key goes with the accepted call, and with the request for the list of tools, which comes before any decision.

The answers to 1, 2 and 4 are not drawn. The AI provider also gets the {term}`reason code` of a refusal, not its text.
```

- **Keys.** The {term}`agent program` holds its {term}`agent key` and no {term}`tool key`. The {term}`gate` holds the {term}`gate key`, the tool keys and the {term}`handle secret`. reststroke keeps only the SHA-256 hashes of the gate keys and agent keys.
- **Data.** reststroke reads and writes the calls, the rules and the {term}`audit` in the database of your Django project.
- **The route that must not exist.** Your network must keep the agent program away from each {term}`tool server`. reststroke cannot do it: a tool with a [route around the gate](security-model.md#tool-keys) is not protected.
- **The AI provider.** It is outside your control. The agent program sends it the prompts and the results of the tools.

In {term}`sign-in mode`, the agent program also sends the {term}`token` of the user on arrow 1. The gate checks this token and takes the {term}`requester` from it, so the agent program no longer names them. The list of the agent still applies.

## The guarantees

The rows that a lead developer checks first come first. Each row links the section that explains the guarantee and the test file that proves it. "The host still does" names what stays with the host.

| Guarantee | Proof | Serves | The host still does |
|---|---|---|---|
| [What runs is what the person accepted, at most once, with the rights checked again before the forward.](how-it-works.md#the-exact-call-at-most-once) | [`test_two_forwards_at_once_forward_once`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_forward.py); [`test_a_call_changed_after_acceptance_goes_back_to_waiting`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_forward.py); [`test_the_forward_that_finds_a_lost_right_sends_requester_right_lost`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_refusal_signal_sources.py) | [ASI03][asi] mitigation 3; ASVS [V2][asvs2] 2.3.3, 2.3.4; [V8][asvs8] 8.3.2 | Makes each tool [drop a call that it already ran](../how-to/host-advice.md#the-tool-drops-a-call-that-it-already-ran). |
| [The agent and Django hold no tool key, and the gate fails closed.](how-it-works.md#tool-keys-in-the-gate-fail-closed) | [`test_no_tool_key_leaves_the_gate`](https://github.com/tryph0n/django-reststroke/blob/main/tests/gate/test_gate_arrival.py) | [LLM01][llm01] mitigation 4; [LLM06][llm06] mitigation 4 (in part); [SP 800-53][sp80053] SC-24, SC-7(5) | Keeps the key files of the gate out of reach of the agent program, gives each tool key only the rights that its tool needs, and [changes a leaked key](../how-to/operator-tasks.md#a-leaked-tool-key). |
| [No model output decides a call: rules that persons wrote decide first, the strictest wins, and with no rule the call waits for a person.](how-it-works.md#rules-and-requester-rights) | [`test_a_refuse_or_ask_rule_wins_over_an_accept_rule`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_rules.py) | LLM06 mitigation 7; ASI02 mitigation 4 (in part); SP 800-53 AC-3; ASVS V8 8.3.1; [Microsoft AI Red Team][msred] | Puts each tool of the agent behind the gate and [writes the rules](../how-to/write-and-activate-rules.md). |
| [A call to a tool marked "may send data out", the default for a new tool, passes only when a person accepts it: no accept rule passes it.](how-it-works.md#exfiltration-mitigation) | [`test_an_accept_rule_written_before_the_mark_does_not_accept`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_rules.py) | LLM01 mitigation 5; LLM06 mitigation 6; ASI02 mitigations 1 (in part), 7 | Removes the mark only from a tool that cannot send data out, and [bounds what a read tool returns](../how-to/host-advice.md#a-read-tool-returns-a-bounded-size). |
| [The person decides on the call itself: its exact arguments, the reason of the wait, the requester and the agent, with a hidden character in a visible form.](../how-to/decide-calls-in-the-inbox.md#2-read-the-call) | [`test_a_format_character_shows_as_an_escape_and_never_raw`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_decision_view_agent.py) | [LLM05][llm05]; ASI02 mitigation 2 (in part); [AI Act][ai14] 14(4)(a), (c); Microsoft AI Red Team; [Microsoft Learn, approval requests][msapproval] | Writes [the texts "what to check"](../how-to/add-a-tool.md#give-the-tool-a-kind-of-work) of each tool and kind of work, and trains the persons who decide. |
| [Only a person with the right decides. A call above the rights of its requester goes to another person, and a tool can keep the decision of one's own call to chosen groups (off by default).](how-it-works.md#who-may-decide-a-call) | [`test_only_a_right_that_covers_the_level_of_a_call_decides_it`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_decision_level.py); [`test_a_decider_accepts_a_call_above_the_rights_where_the_requester_may_not`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_call_class.py); [`test_a_reserved_own_call_needs_the_reserved_right_or_another_person`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_call_class.py) | LLM06 mitigations 5 (in part), 6; ASI03 mitigation 4; ASI09 mitigation 1; SP 800-53 AC-5 (in part), AC-3(2) (in part); ASVS V2 2.3.5 (in part); V8 8.3.3 (in part); [AI Act][ai26] 26(2); [Microsoft Learn, oversight][msoversight]; [IBM, accountability][ibmaccount] | Gives the right only to persons with the competence and the authority, [keeps the decision of own calls to chosen groups](../how-to/add-a-tool.md#6-give-the-rights) when a requester must not decide their own call, and [names the sign-in ways that may decide](../how-to/person-sign-in-ways.md). |
| [The audit is append-only in the ORM and the admin, and only `purge_audit` deletes its entries, after the retention that the host sets.](how-it-works.md#activation-by-another-person-append-only-audit) | [`test_no_audit_row_changes_or_goes_through_the_orm`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_audit_protection.py) | AI Act [12(1)][ai12], [26(6)][ai26]; [agentic threats][agentic] T8; SP 800-53 AU-3, AU-11, AU-9 a (in part); ASVS [V16][asvs16] 16.2.1, 16.3.2, 16.4.2 (in part); [NIST AI 600-1][ai600] MS-4.2-004; Microsoft Learn, [audit trail][msaudit] (in part); IBM, accountability | Keeps the entries at least six months for a high-risk system (AI Act 26(6)) and gives the app [a database role that cannot change the audit](../how-to/audit-database-role.md). |
| [A person stops an agent at once: its open calls are refused and the stop is recorded. An agent key past its end date stops its calls too: the open calls of an ended key are refused.](../how-to/decide-calls-in-the-inbox.md#7-stop-an-agent) | [`test_the_person_confirms_the_stop_and_the_agent_and_its_open_calls_stop`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_inbox_stop_agent.py); [`test_the_command_refuses_an_open_call_of_an_ended_key_with_no_request_of_the_gate`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_expire_ended_key_calls.py) | AI Act [14(4)(e)][ai14]; [NIST AI RMF][airmf] MANAGE 2.4; ASI10 mitigation 4; SP 800-53 AC-2(3); [IBM, emergency shutdown][ibmstop] | Stops the agent program itself, and writes when a person stops an agent. |
| [Silence means no: a call that nobody decides before its deadline expires, and no timeout accepts.](how-it-works.md#human-in-the-loop-approval) | [`test_a_pass_expires_only_the_waiting_calls_past_their_deadline`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_expiry.py) | AI Act 14(4)(d); SP 800-53 SC-24; [Microsoft Learn, timeouts][mstimeouts] | Runs [`expire_calls`](../how-to/scheduled-jobs.md#expire_calls) on a schedule. |
| [A rule text acts only after another person activates it; a superuser may activate their own text, and the record marks it.](how-it-works.md#activation-by-another-person-append-only-audit) | [`test_a_second_person_activates_a_rule_and_the_record_names_them`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_activation.py) | SP 800-53 CM-5(4), AC-5; ASVS V2 2.3.5; NIST AI RMF MAP 3.5 | Gives the right to write the rules and the right to activate them to different persons. |
| [Limits on how much passes: an accept rule can have a daily budget, and the calls above the rights of a requester have a daily limit.](how-it-works.md#rules-and-requester-rights) | [`test_the_call_past_the_budget_waits_with_the_budget_code`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_rules.py) | LLM06 (rate limits); ASI02 mitigation 5; ASVS V2 2.4.1 | Sets the budgets and [`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](../reference/settings.md#reststroke_daily_above_rights_limit). |
| [Personal data stay only as long as the host chooses: `empty_content` empties the content of the finished calls, and the audit keeps the proof.](../how-to/personal-data.md) A call that stays accepted because it never ran keeps its content until `purge_audit` removes it. | [`test_a_final_call_before_the_cut_is_emptied_and_marked_with_its_proof_kept`](https://github.com/tryph0n/django-reststroke/blob/main/tests/test_content_emptying.py) | GDPR [5(1)(e)][gdpr5], [25(2)][gdpr25], [30(1)][gdpr30], [32(1)(b)][gdpr32] (in part) | As the controller, [sets the retention](../how-to/personal-data.md#the-tasks-of-the-data-controller), runs both commands on a schedule, keeps the records of article 30 and assesses the impact when the GDPR asks for it. |

## Who stays in charge

A rule that persons wrote and activated may accept a call. A person stays in charge of each call that no check and no rule decides: it waits for someone with the right to decide.

A call that nobody decides before its deadline is refused, and no timeout accepts. reststroke shows the person the exact call, but it cannot make them read it.

## What reststroke does not cover

The [security model](security-model.md) gives each limit with the risk and the task of the host. These ones matter most for the rows above:

- [Rubber-stamp approval](security-model.md#rubber-stamp-approval): a person can accept every call without reading it.
- [Leak through the read tools](security-model.md#leak-through-the-read-tools): a read tool can return data that the requester may not see.
- [Tools called with no person](security-model.md#tools-called-with-no-person): reststroke checks only the calls through the gate.
- [Prompt injection](security-model.md#prompt-injection): reststroke does not detect it.
- [Data that leave reststroke](security-model.md#data-that-leave-reststroke): the arguments of an accepted call go to the tool, and its results to the agent and its AI provider.
- [Superusers](security-model.md#superusers): a superuser decides any call at any level, their own included, but not an own call that arrived above their rights.
- [The technical team](security-model.md#the-technical-team): the audit is protected in the ORM and the admin, not against raw SQL.
- [At most once](security-model.md#at-most-once): when a tool server does not answer, the outcome of the call is "unknown".

## Regulatory position

reststroke is a component and makes no claim about a legal text. The host that builds an agent with it is the provider or the deployer in the sense of the AI Act.

A chat that talks to people falls under [article 50](https://artificialintelligenceact.eu/article/50/)(1). A use listed in Annex III adds [article 14](https://artificialintelligenceact.eu/article/14/) and [article 26](https://artificialintelligenceact.eu/article/26/) from 2 December 2027 ([regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj)).

## How it is built and checked

[How reststroke is built and checked](../project/how-it-is-built.md) gives the checks of each change, and the [security policy](../project/security.md) tells how to report a vulnerability.

## Sources

- [OWASP LLM01, Prompt Injection][llm01]
- [OWASP LLM05, Improper Output Handling][llm05]
- [OWASP LLM06, Excessive Agency][llm06]
- [OWASP Top 10 for Agentic Applications for 2026][asi] (ASI02, ASI03, ASI09, ASI10)
- [OWASP, Agentic AI threats and mitigations][agentic]
- OWASP ASVS 5.0: [V2][asvs2], [V8][asvs8] and [V16][asvs16]
- [NIST SP 800-53 Rev. 5][sp80053]
- [NIST AI RMF 1.0][airmf]
- [NIST AI 600-1][ai600]
- EU AI Act: [article 12][ai12], [article 14][ai14], [article 26][ai26] and [article 50](https://artificialintelligenceact.eu/article/50/), and [Regulation (EU) 2026/1744](https://eur-lex.europa.eu/eli/reg/2026/1744/oj)
- GDPR: [article 5][gdpr5], [25][gdpr25], [30][gdpr30] and [32][gdpr32]
- Microsoft Learn: [timeouts][mstimeouts], [audit trail][msaudit], [approval requests][msapproval] and [oversight][msoversight]
- [Microsoft AI Red Team, failure modes of agentic AI][msred]
- IBM: [accountability][ibmaccount] and [emergency shutdown][ibmstop]

[llm01]: https://genai.owasp.org/llmrisk/llm01-prompt-injection/
[llm05]: https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/
[llm06]: https://genai.owasp.org/llmrisk/llm062025-excessive-agency/
[asi]: https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/
[agentic]: https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/
[asvs2]: https://github.com/OWASP/ASVS/blob/master/5.0/en/0x11-V2-Validation-and-Business-Logic.md
[asvs8]: https://github.com/OWASP/ASVS/blob/master/5.0/en/0x17-V8-Authorization.md
[asvs16]: https://github.com/OWASP/ASVS/blob/master/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md
[sp80053]: https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final
[airmf]: https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf
[ai600]: https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf
[ai12]: https://artificialintelligenceact.eu/article/12/
[ai14]: https://artificialintelligenceact.eu/article/14/
[ai26]: https://artificialintelligenceact.eu/article/26/
[gdpr5]: https://gdpr-info.eu/art-5-gdpr/
[gdpr25]: https://gdpr-info.eu/art-25-gdpr/
[gdpr30]: https://gdpr-info.eu/art-30-gdpr/
[gdpr32]: https://gdpr-info.eu/art-32-gdpr/
[mstimeouts]: https://learn.microsoft.com/en-us/training/modules/aaai-design-human-in-loop-approval-workflows/3-implement-approval-workflows-agent-actions#timeout-handling-and-escalation-paths
[msaudit]: https://learn.microsoft.com/en-us/training/modules/aaai-design-human-in-loop-approval-workflows/3-implement-approval-workflows-agent-actions#audit-trail-for-all-approval-decisions
[msapproval]: https://learn.microsoft.com/en-us/training/modules/aaai-design-human-in-loop-approval-workflows/3-implement-approval-workflows-agent-actions#designing-approval-requests-for-human-reviewers
[msoversight]: https://learn.microsoft.com/en-us/training/modules/aaai-design-human-in-loop-approval-workflows/5-configure-audit-workflows-regulated-decisions#compliance-posture-for-automated-decision-systems
[msred]: https://www.microsoft.com/en-us/security/blog/2026/06/04/updating-taxonomy-failure-modes-agentic-ai-systems-year-red-teaming-taught-us/
[ibmaccount]: https://www.ibm.com/think/insights/accountability-gap-autonomous-ai
[ibmstop]: https://www.ibm.com/think/insights/ai-agent-governance
