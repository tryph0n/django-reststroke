# The diagrams

This page lists each diagram of the docs and of the two READMEs, with what makes it false. Read it before you change a diagram, and when a change of the code can make one false.

<!-- GitHub also shows this page, under the files of the folder. So it uses no role and no directive of the site, which GitHub shows as raw text: no {term} link and no {figure}. -->

A diagram is a pair of files in `doc/diagrams/`: the source `<name>.drawio`, with one element on each line, and the PNG `<name>.drawio.png` exported from it. [Rule 16 of "Write the docs"](../project/write-the-docs.md#diagrams-names-and-labels) says how to draw it.

To change a diagram:

1. Edit its source, in draw.io or as text.
2. Export it (with no name, the script exports each diagram):

   ```sh
   scripts/diagrams.sh <name>
   ```

3. Open the PNG at full size, and look at each arrow and each label.
4. Correct its section below and the page that shows it, then commit the two files with them.

The export needs:

- draw.io desktop 30.2.4 or later. An older version writes the copy of the diagram in a form that strict PNG readers refuse, or cannot read it back.
- A display, or `xvfb-run` when `DISPLAY` is not set. The script unsets `DBUS_SESSION_BUS_ADDRESS`, which hangs the export on WSL2.

To list the labels of a diagram:

```sh
grep -o 'value="[^"]*"' doc/diagrams/<name>.drawio
```

When you rename a word or a code of the product, search it in the labels. Search one word at a time, because a label can go to a new line between two words:

```sh
grep -il '<word>' doc/diagrams/*.drawio
```

Each section below has the name of its diagram as its title. A new diagram gets a section, and a diagram that goes takes its section with it. The last list of a section holds the few files whose change makes the diagram false most often. It names files and not folders, because a folder would name the diagram at almost each change.

This command names each diagram whose watched files changed in the commits of your branch, with what makes it false. Run it before the merge and read each diagram that it names, because it knows files, not facts:

```sh
uv run --no-project python -I scripts/check_diagrams.py --since origin/main
```

In a clone of a fork, give `upstream/main`.

## call-overview

![The agent, with no tool key, calls the gate, which holds the keys and reaches your tools. The gate asks reststroke if a call may pass.](call-overview.drawio.png)

- **Answers:** where does a tool call go, and who says if it may pass?
- **Shown in:** [the README](https://github.com/tryph0n/django-reststroke/blob/main/README.md#how-a-tool-call-passes) and [the home page of the docs](../index.md), which includes it.
- **False when:** a part comes or goes between the agent and the tools, or another part holds the tool keys. Also when the gate no longer asks reststroke before a call, or when something other than a rule or a person can accept one.
- **Look at it when these change:**
  - `src/reststroke/gate/config.py`
  - `src/reststroke/urls.py`

## call-checks

![The eight checks of a tool call, in three rows: at once, if a person must decide, and before any accepted call goes out.](call-checks.drawio.png)

- **Answers:** which checks does a call go through, in which order, and what happens when one fails?
- **Shown in:** [How it works](../explanation/how-it-works.md).
- **False when:** a check comes, goes, moves in the order or looks at another thing. Also when a failed check gives another answer: its status, its code, or a call that waits in place of a refusal.
- **Look at it when these change:**
  - `src/reststroke/gate/server.py`
  - `src/reststroke/gate/agent_key.py`
  - `src/reststroke/gate/sign_in.py`
  - `src/reststroke/calls/arrivals.py`
  - `src/reststroke/calls/decisions.py`
  - `src/reststroke/calls/forwards.py`
  - `src/reststroke/rules/evaluation.py`

## call-path-sequence

![Sequence of one call that waits for a person: the requests and answers of the agent program, the gate, reststroke and the tool server.](call-path-sequence.drawio.png)

- **Answers:** which request goes when, for a call that waits for a person in key mode?
- **Shown in:** [ADR-004, "Decision"](../adr/004-gate-interface.md#decision).
- **False when:** a request between two parts comes, goes or moves, or a route of the gate changes its method or its path. Also when an answer no longer gives what its label says, or when a check in a box comes, goes or moves.
- **Look at it when these change:**
  - `src/reststroke/gate/server.py`
  - `src/reststroke/gate/client.py`
  - `src/reststroke/gate/agent_key.py`
  - `src/reststroke/urls.py`
  - `src/reststroke/views.py`
  - `src/reststroke/calls/forwards.py`

## trust-boundaries

![Data flow diagram of one tool call, with the keys that each part holds and the trust boundaries between the parts.](trust-boundaries.drawio.png)

- **Answers:** in key mode, who holds which key, and what crosses from one part to another?
- **Shown in:** [Guarantees mapped to the guidance, "The trust boundaries"](../explanation/guarantees-map.md#the-trust-boundaries).
- **False when:** a part, a store or a flow between two parts comes or goes, or a new flow leaves the machines of the host. Also when a part gets or loses a key, or when reststroke keeps more of a key than its hash.
- **Look at it when these change:**
  - `src/reststroke/gate/config.py`
  - `src/reststroke/gate/server.py`
  - `src/reststroke/gate/client.py`
  - `src/reststroke/gate/agent_side.py`
  - `src/reststroke/utils/keys.py`

## sign-in-proofs

![Flow of a request: the gate checks the token of the user, and reststroke checks the agent key that the gate passes on.](sign-in-proofs.drawio.png)

- **Answers:** in sign-in mode, which proof does each party send, where does it travel, and who checks it?
- **Shown in:** [Set up the sign-in mode for production](../how-to/sign-in-production.md#the-two-proofs-of-a-call).
- **False when:** the token or the agent key travels in another place, another part checks one of them, or the gate passes the token on. Also when the gate gets the signing keys from another party.
- **Look at it when these change:**
  - `src/reststroke/gate/sign_in.py`
  - `src/reststroke/gate/agent_key.py`
  - `src/reststroke/gate/server.py`
  - `src/reststroke/calls/arrivals.py`

## workflow

![Five steps from left to right: plan and issue, build, check, tests, read and merge. An arrow goes back from check to build: fixed, then checked again.](workflow.drawio.png)

- **Answers:** who does each step of a change, from the plan to the merge?
- **Shown in:** [the README](https://github.com/tryph0n/django-reststroke/blob/main/README.md#design-decisions-and-checks), under "The workflow", and [the home page of the docs](../index.md), which includes it.
- **False when:** a step of "The workflow" in the README comes, goes or moves, or another person or agent does it. Also when a failed check no longer goes back to the build.
- **Look at it when these change:**
  - `README.md`

## build-checks

![From a commit to PyPI in five stages: commit, pull request, before a release, push to main, release. Each stage has its hooks or its jobs.](build-checks.drawio.png)

- **Answers:** what checks a change at each stage, from a commit to PyPI, and which steps need a person?
- **Shown in:** [How it is built and checked](../project/how-it-is-built.md).
- **False when:** a local hook, a workflow or a job is new, renamed or removed, or a workflow starts at another stage. Also when a step moves between a person and an automatic run. The picture groups the hooks under its own words, such as "Lint and format", and the table of the page gives their names.
- **Look at it when these change:**
  - `.pre-commit-config.yaml`
  - `.github/workflows/ci.yml`
  - `.github/workflows/pr.yml`
  - `.github/workflows/newest.yml`
  - `.github/workflows/release.yml`

## demo-containers

![The containers of the demo with compose.yaml and compose.real.yaml: the services, their networks, the secrets, the published ports and the calls.](demo-containers.drawio.png)

- **Answers:** which container of the demo reaches which other one, and which secret does each one hold?
- **Shown in:** [the README of the demo, "The containers"](https://github.com/tryph0n/django-reststroke/blob/main/demo/README.md#the-containers).
- **False when:** a service, a network, a published port or a secret of the two Compose files comes, goes or changes. Also when a service joins or leaves a network, or when a call between two containers carries another key. Also when the allow list of the proxy changes.
- **Look at it when these change:**
  - `compose.yaml`
  - `compose.real.yaml`
  - `demo/egress_proxy/proxy.py`
