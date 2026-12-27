# Start without a Django project

You run agents and tool servers but have no Django project. This page gives you a ready folder, `examples/minimal_host/`: with it you send one call, accept it in the {term}`inbox` and see its tool run, on one machine.

Four processes run on your machine, each in its own terminal: Django, which holds the calls and the decisions, and outside Django the {term}`tool server`, the {term}`gate` and the {term}`agent program`. The agent program of the folder uses no model; with your own agent, the model runs at its provider.

## Quick start

You need Python 3.12 or later, Git, and Docker for PostgreSQL. Run the commands in the folder, in this order:

1. Get the folder of the release, and start PostgreSQL:

   ```sh
   git clone --depth 1 --branch v{{ version }} https://github.com/tryph0n/django-reststroke.git
   cd django-reststroke/examples/minimal_host
   docker compose up -d --wait
   ```

   If port 5432 is taken, run `export POSTGRES_PORT=5433`, then the last command again. Run this `export` line in the terminal of Django too (step 6).

2. Install reststroke with the extra `gate`, and the PostgreSQL driver:

   ```sh
   python -m venv .venv && . .venv/bin/activate
   # django-reststroke {{ version }}, with the extra gate, and the driver
   pip install -r requirements.txt
   ```

3. Make the tables and the superuser, who is the requester and the person who decides:

   ```sh
   export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
   python manage.py migrate
   python manage.py createsuperuser
   ```

4. Make the {term}`gate key`, then paste the hash that it prints into `RESTSTROKE_GATE_KEY_HASHES` in `mysite/settings.py`:

   ```sh
   python manage.py new_gate_key gate.key
   ```

5. Make the {term}`handle secret` and the {term}`tool key`:

   ```sh
   python -m reststroke.gate.new_handle_secret handle.secret
   (umask 077; python -c 'import secrets; print(secrets.token_urlsafe(32))' > tool.key)
   ```

6. Start Django, the {term}`tool server` and the gate, each in its own terminal in the same folder with `.venv` active. In the first one, run the `export` line of step 3 again:

   ```sh
   python manage.py runserver
   python tool_server.py
   python -m reststroke.gate gate.toml
   ```

7. Sign in at `http://127.0.0.1:8000/admin/` with the superuser. Add an agent with a name, a purpose and your user under "Requesters". Click "Save and continue editing", then "Make a new key", confirm, and copy the key into the file `agent.key`.

8. Run the agent program. It sends one call and waits:

   ```sh
   python agent.py --requester <your user name>
   ```

9. Open `http://127.0.0.1:8000/inbox/`, open the call and click "Accept this call". The agent program prints `Line added to notes.txt: Hello from the agent`, and the file `notes.txt` holds that line.

## In detail

- Each step follows a page of this site: [Install in your project](install.md) for the settings and the sign-in pages, [Run the gate and add an agent](../how-to/gate-and-agent.md) for steps 4 to 8 (the agent form is its steps 5 to 7), and [Add a tool](../how-to/add-a-tool.md) for the tool of the migration of the folder.
- [Decide calls in the inbox](../how-to/decide-calls-in-the-inbox.md) explains the pages of step 9.
- The agent program calls the helper `reststroke.gate.agent_side` ([Public API](../reference/public-api.md)). Replace it with the agent of your framework.
- [Connect an agent framework to the gate](../how-to/agent-frameworks.md) gives the recipes of the FastMCP client, the OpenAI Agents SDK and Pydantic AI.
- [Rules](../how-to/write-and-activate-rules.md) accept a tool without a person. The tool of the folder has no rule, so its call waits.

## Limits

The folder runs on one machine: the Django development server, `DEBUG` on and the database on 127.0.0.1. It is not a deploy: the password of the database is a fixed example value.

For a production host, start with the [deployment checklist of Django](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/). Then follow the checklist of [Host advice](../how-to/host-advice.md#checklist) and [Run the gate across machines](../how-to/gate-on-other-machines.md).

A CI job runs these steps on a fresh copy of the folder of each commit, with `scripts/check_minimal_host.py`. The job takes the folder and reststroke from the commit, so it does not test the download of the tag or the install from PyPI.

## Next

- [Run the gate and add an agent](../how-to/gate-and-agent.md): the steps that the folder did for you.
