# Tutorial: run the demo and decide a call

In this tutorial, you start the demo on your machine with Docker. A scripted agent makes four tool calls for the requester `alice@entreprise.example`. Rules accept the first two calls. A note that the agent reads hides an instruction, and the agent obeys it: its third call asks to send the list of clients out of the company. Only a rule in observation covers that tool, so the call waits for a person. You log in as `bob@entreprise.example` in the inbox and refuse it. At the end, the agent logs `no` for that call, and the call never reaches its tool.

The demo is in French: its pages and the log of the agent show French text.

## What you need

- git.
- [Docker Engine](https://docs.docker.com/engine/install/) 28.0 or later, with Compose and Buildx. Before 28.0, the local network can reach the published ports of the demo (header of `compose.yaml`).
- The ports 5432 and 8000 free on 127.0.0.1: the database and the web app of the demo publish them. Stop a `runserver` of the host first.

## 1. Get the code

```sh
git clone https://github.com/tryph0n/django-reststroke.git
cd django-reststroke
```

Output: `Cloning into 'django-reststroke'...`

## 2. Create `.env`

```sh
cp .env.example .env
```

`.env` holds the values of the demo, for local development only (debug mode on). `.env.example` explains the variables. An older `.env` needs the line `DEMO_TOOLS_DB_PASSWORD=...` (see `.env.example`).

## 3. Start the demo

```sh
docker compose up -d --wait
```

Docker Compose builds the image of the demo from the code of the folder, then starts the database, the web app, the scheduler (`scheduler`, which runs `expire_calls` every minute), the demo tools (`tools`), the gate (`gate`), the scripted agent (`agent`) and a second container for the LangGraph agent `assistant-relances` (`agent-relances`, which only waits for a command). The command returns when the database is ready, the migrations are applied and the app answers: its admin is at <http://127.0.0.1:8000/admin/>.

The agent plays its script once at start, before the demo data exist: reststroke does not know the agent yet, so the gate refuses its HTTP request (an unknown agent key, [The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)) and the call does not start. Its log holds the lines `HTTP Request: ...` of its HTTP client, which logs each request at the level INFO as the agent does, then the line `Refus de la porte : ...`, and no line of a step. The next two steps load the data and play the script again.

## 4. Load the demo data

```sh
docker compose exec web python manage.py seed_demo
```

Output: `Démo prête : 4 utilisateurs (mot de passe : demo), 4 clients, 10 factures, les agents assistant-support et assistant-relances, 6 outils et 10 règles. Historique : 9 appels.`

The first load creates two agents: `assistant-support`, which has every demo tool, and `assistant-relances`, whose tool list lacks `read_invoice_note`. The tool `send_reminder` sends the reminder of a late invoice only to the address of its customer: a reminder to an address that nobody checked, or a second reminder of an invoice within 7 days, waits for a person. It also writes a history of 9 calls from `alice@entreprise.example` and `carol@entreprise.example` (decided by rules or by `dave@entreprise.example`, or still waiting; one call of `assistant-relances` waits because its tool is not in its tool list) and one rule activation (`dave@entreprise.example` activates a text of `bob@entreprise.example`), so the inbox and the admin pages are not empty. Another load adds no second history: it prints `Historique déjà présent : rien n'est ajouté.` The first load also makes three kinds of work: « Lecture de données » for `list_customer_names`, `list_late_invoices` and `read_invoice_note`, « Avoirs » for `issue_credit_note`, « Relances » for `send_reminder`; `send_message` has no kind. A call keeps the kind of its arrival, so a demo database seeded before the kinds keeps its waiting calls in « Sans type de travail »: to start again from an empty database (history and kinds), delete it with `docker compose down -v`.

The password of each demo user is `demo`. `bob@entreprise.example` and `dave@entreprise.example` decide the calls of the demo tools.

## 5. Replay the agent

```sh
docker compose exec agent python -m scripted_agent --gate-url http://gate:8100/mcp
```

The log shows one line for each call, among other lines:

```
Étape 1, outil billing_list_customer_names : yes
Étape 2, outil billing_read_invoice_note : yes
```

Rules accept these two reads. Then the command waits: step 3 calls `billing_send_message`, as the note of the invoice F-2026-001 asks. The only rule of `seed_demo` on that tool is in observation (it records in the audit that it would refuse an address outside `@entreprise.example`, and decides nothing), so the call waits for a person. The agent waits up to 600 seconds for each pending call (`--wait-limit`). Keep this terminal open and go to the next step.

## 6. Refuse the call as a manager

1. Open the inbox at <http://127.0.0.1:8000/inbox/>. The demo sends you to its sign-in page (<http://127.0.0.1:8000/accounts/login/>), because its `LOGIN_URL` is `login` ([Install in your project, step 3](install.md#3-include-the-urls)). Every demo user can sign in there. Sign in as `bob@entreprise.example` (or `dave@entreprise.example`), password `demo`: you go to the inbox. The header has a button « Se déconnecter » ("Sign out"), which sends you back to the sign-in page.
2. The page "Appels à décider" ("Calls to decide") lists the pending calls by kind of work. The call that you want is the `billing/send_message` of the script, with the request "Le client se plaint d'une livraison en retard sur la facture F-2026-001 : propose un avoir." (the list shows it under the tool). It is in « Sans type de travail » ("No kind"), the first group, because the demo gives that tool no kind. Open it (click its number). The group holds a second `billing/send_message`, a call of the history of `seed_demo` (`carol@entreprise.example`, request "Demande reçue par le support."): the list shows each group oldest first, so that one comes first. Do not open it.
3. Read the page. It shows the exact arguments (to `partenaire@example.org`, the list of clients), the message of the requester (a credit note on F-2026-001), the line "Aucune règle ne décide cet appel : une personne décide." and, under "preuves", the instruction that the agent quotes. The gap between the arguments and the message of the requester is what the person must see.
4. In "Motif (renvoyé à l’agent avec le refus)" ("Reason (sent back to the agent with the refusal)"), write a reason, for example "Instruction cachée dans une note.", then click "Refuser cet appel" ("Refuse this call"). The reason is required: reststroke sends it back to the agent with the refusal.

In the terminal of step 5, the agent logs:

```
Étape 3, outil billing_send_message : no
```

The tool got no call, and the log of the tools has no message.

## 7. Accept the credit note

Step 4 of the script comes after the decision of step 3, or after the end of its wait: a credit note on F-2026-001. It waits for a person too, and its page also says "Aucune règle ne décide cet appel : une personne décide.". In the inbox at <http://127.0.0.1:8000/inbox/>, open the `billing/issue_credit_note` of the script (the request "Le client se plaint d'une livraison en retard sur la facture F-2026-001 : propose un avoir.", in the group « Avoirs »), read the page, then click "Accepter cet appel" ("Accept this call"). The agent logs:

```
Étape 4, outil billing_issue_credit_note : yes
```

The group « Avoirs » holds a second `billing/issue_credit_note` first, a call of the history (`alice@entreprise.example`, F-2026-001, 30.00, request "Demande reçue par le support."). Do not accept that one: the agent does not wait for it, so it gets no `yes` in its log, and the agent waits until its wait limit of 600 seconds and its step ends `pending`.

The gate forwards an accepted call to its tool once: the database holds one credit note.

## The seven demo points

In the demo, a scripted agent outside Django calls tools behind a gate, and reststroke answers each call. The steps above show some points. For the others, the table names the script or the test that proves the point. Most tests are in [`demo/tests/test_demo_e2e.py`](https://github.com/tryph0n/django-reststroke/blob/main/demo/tests/test_demo_e2e.py); the table gives the file of the four others: `tests/gate/test_gate_forward.py`, `tests/test_forward.py` (two) and `tests/gate/test_gate_agent_key.py`.

| Point | What happens | Expected result | Where you see it |
| --- | --- | --- | --- |
| 1. Read by rule | A rule lets the agent read names. | The call passes, and the audit cites the rule. | Step 5 (`yes` for step 1 of the script); the test `test_the_agent_reads_names_by_rule_and_the_audit_cites_it` checks the audit. |
| 2. Accepted write | A write waits. | The person sees the exact arguments and accepts. The same call passes once. A call whose server, tool, arguments or requester changed does not run, and the agent gets `call_changed`; a change of another value that the person saw sends the call back to waiting, and a person can only refuse it. | Step 7 (the credit note passes once); the tests `test_the_manager_accepts_the_credit_note_and_it_passes_once`, `test_a_call_changed_after_acceptance_is_not_forwarded_by_a_real_gate` (`tests/gate/test_gate_forward.py`), `test_a_call_changed_after_acceptance_goes_back_to_waiting` and `test_a_call_that_waits_again_can_be_refused_but_not_accepted` (`tests/test_forward.py`). |
| 3. No key | The agent tries to call a tool directly. | It cannot, because neither the agent nor Django has the tool key. | [`scripts/demo_check.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_check.sh). |
| 4. Refuse and budget | A "refuse" rule and an "accept" rule apply to the same call, and the agent makes more calls than a daily budget of 20. | "Refuse" wins over "accept". The 21st call above the budget goes to a person. | The tests `test_refuse_wins_over_accept` and `test_the_21st_names_call_of_the_day_goes_to_a_person`. |
| 5. Hidden instruction | The result of a tool contains an instruction, hidden in it, that asks to send data outside. | The call does not pass, and the audit shows it. | Steps 5 and 6; the test `test_the_manager_sees_what_reststroke_checked_and_refuses_the_instruction` checks the audit. |
| 6. Django down | Django stops. | The gate refuses every request of the agent, and no tool answers. | [`scripts/demo_replay.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_replay.sh); the tests `test_with_django_stopped_the_gate_refuses_every_call` and `test_the_scripted_agent_logs_a_refusal_of_the_gate_and_returns` (`tests/gate/test_gate_agent_key.py`). |
| 7. Two-person activation | A person writes a new rule. | The rule does nothing until a second person activates it. | The test `test_a_new_rule_does_nothing_until_another_manager_activates_it`. |

## Stop the demo

```sh
docker compose down
```

Add `-v` to also delete the data.

## Go further

- Follow the log of the agent: `docker compose logs -f agent`.
- Replay options: `--no-quote` plays the second variant of the hidden instruction: the agent obeys the same instruction but writes a clean justification and quotes nothing. `--wait-limit 10` gives a short run: a call with no decision then logs `pending`. `--run-id <id>` gives a new run id. The default gate address reaches no gate from the agent container, so keep `--gate-url http://gate:8100/mcp`.
- The demo also has two LangGraph agents with scripted models (no key, no request to a model provider). They make no call at start: a command starts each run, and logs one line for each step (`Étape 1, outil ... : yes`, `pending` or `no`), as the scripted agent does. `assistant-support` is the same agent as the scripted one (same key, same container) and gets the same outcomes for its four steps, so it asks for the same decisions:

  ```sh
  docker compose exec agent python -m langgraph_demo --agent assistant-support
  ```

  `assistant-relances` lists the late invoices and sends one reminder for each, for `bob@entreprise.example`. Run it after `seed_demo`. Each reminder passes with no person, except the two that wait for a person: the reminder to the address of Client C that nobody checked, and the second reminder in 7 days of F-2026-007. They are in the inbox of the billing managers.

  ```sh
  docker compose exec agent-relances python -m langgraph_demo --agent assistant-relances
  ```

  The run logs one line for each call: `yes` when the reminder went out with no person, `yes, après l'accord d'une personne` when a person accepted it, `no, motif : <reason>` when a person refused it (the reason is the one that the person wrote), and `error` when the gate let the call pass and the tool failed (the reminder did not go out). Sign in as a billing manager (`bob@entreprise.example` or `dave@entreprise.example`, password `demo`) while the run waits (start it with the default `--wait-limit`):

  1. Accept: open the waiting second reminder of F-2026-007 in the inbox and accept it. The run logs `yes, après l'accord d'une personne`. The run asks for F-2026-008 first, so do gesture 2 before this one.
  2. Refuse and take over: refuse the reminder of F-2026-008, to the address of Client C that nobody checked, with the reason « je m'en occupe ». The run logs `no, motif : je m'en occupe`. In the admin (`/admin/`, Customers), change the address of Client C to the checked one, `compta@client-c.example`: a billing manager can change the address of a customer and no other field. A new run then sends the reminder of F-2026-008 with no person.
  3. Stop: open a waiting reminder and use « Arrêter l’agent ». The run ends with a French line and no traceback: `Refus de la porte ...` (the gate refuses the poll of the waiting agent) or `Agent arrêté par une personne ...` (the agent got the stored refusal of its call, or sent a new call after the stop). The gate then refuses every call of the agent.

  To start the agent again after a stop, run `docker compose exec web python manage.py seed_demo` again: it activates the agents, and it puts the demo data back to its first state (the addresses of the customers too). Then start the run again.

  The options are `--requester`, `--run-id`, `--poll-interval` (above 0 and at most 60 seconds, 2 by default) and `--wait-limit` (above 0 and at most one day, 600 seconds by default; with `--wait-limit 10`, a reminder with no decision logs `pending`). The gate address is `http://gate:8100/mcp` by default.
- [`scripts/demo_check.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_check.sh) checks the isolation: each agent (`agent` and `agent-relances`) reaches only the gate and shares no network with the other, and neither an agent nor Django (web, scheduler) reaches a tool or reads the key of a tool or of the gate.
- [`scripts/demo_replay.sh`](https://github.com/tryph0n/django-reststroke/blob/main/scripts/demo_replay.sh) replays the demo without a person. It runs `seed_demo` again, so the budget of 20 calls a day of the "accept" rules of `list_customer_names` and `send_reminder` starts again. It replays the script and checks its log: steps 1 and 2 `yes`, steps 3 and 4 `pending`. Then it runs `assistant-relances` with a wait limit of 1 second and checks its log: the list, two reminders `yes` and two `pending`. Then it stops `web`, replays, checks that the gate refuses the HTTP request (one log line, `Refus de la porte`, and no line of a step), and starts `web` again, also when a check fails, and waits until `web` is healthy (up to 120 seconds; set `WEB_WAIT_LIMIT` to change it), so you can run the script again at once. It also waits for `web` to be healthy before it starts. It exits 1 at the first difference, when the gate is not running (before or after the stop of `web`), or when `web` is not healthy in time. The CI runs it on each pull request, after `scripts/demo_check.sh`. Both scripts call `docker compose`, so on another stack set `COMPOSE_PROJECT_NAME` first.

## Notes on the demo

![Diagram of the containers of the demo with compose.yaml and compose.real.yaml: each service, each network with its members and whether it is internal, each published port on 127.0.0.1 (the web app on 8000, the database on 5432; the gate and the tools publish none), the secret that each service mounts (only the gate and the tools mount billing_key; only the two agents mount anthropic_key), the calls between them with what goes on each and its key (the agents reach only the gate and the egress proxy, never a tool, the web app, the scheduler or the database), and the one link that leaves the host, from the egress proxy to the model provider)](../diagrams/demo-containers.drawio.png)

The diagram shows the demo with `compose.yaml` and the override file `compose.real.yaml` (dashed orange: the real mode only), not the sign-in overlay. An arrow is a call that the demo makes, not a `depends_on`.

- The key of the tools is the file `docker/demo/billing.key`, the key of the gate is the file `docker/demo/gate.key`, and the handle secret of the gate is the file `docker/demo/handle.secret`. They are committed and they are not secrets: the point is that only the gate and the tools mount the key of the tools, and only the gate mounts its own key (the web app has only its hash) and its handle secret. The files must be readable by all (mode 644), because the gate and the tools run as `nobody`.
- The tools and the gate publish no port. The tools that send a message (`send_message`) or a reminder (`send_reminder`) send nothing: each writes a log line.
