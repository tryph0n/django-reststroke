# Give the app a database role that cannot change the audit

On PostgreSQL, the running project can connect with a role that has no UPDATE, DELETE or TRUNCATE on the audit tables. A bug of the app, an SQL injection or a stolen password of the app then cannot change the {term}`audit`.

reststroke refuses to change or delete an audit record in the ORM and in the admin, but raw SQL can. This is a step of the {term}`host`: reststroke does not apply it, and its claim stays "append-only in the ORM and the admin".

## Before you start

- PostgreSQL, and a {term}`superuser` or a role with `CREATEROLE`.
- The migration role: the role that owns the tables of the project and runs `migrate`.
- The schema of your tables, `public` below. If other applications use the same schema, grant on the tables of this project only, or use a dedicated schema. The grant of step 2 covers every table of the schema.

## 1. Create the app role

As a superuser or a role with `CREATEROLE`, with your own login settings for the app role:

```sql
CREATE ROLE reststroke_app LOGIN PASSWORD 'change-me';
```

This runs once: a second run fails with "role already exists".

The app role owns no table, is no superuser and is not a member of the migration role. In PostgreSQL, ["the right to modify or destroy an object is inherent in being the object's owner, and cannot be granted or revoked in itself"](https://www.postgresql.org/docs/current/ddl-priv.html). The members of the owning role can inherit that right.

## 2. Grant the rights

As the migration role (or a superuser), run the whole block as one unit:

```sql
BEGIN;

GRANT USAGE ON SCHEMA public TO reststroke_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO reststroke_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO reststroke_app;

REVOKE UPDATE, DELETE, TRUNCATE ON
    reststroke_agentstateentry,
    reststroke_auditentry,
    reststroke_decisionrightentry,
    reststroke_groupmembershipentry,
    reststroke_personstatusentry,
    reststroke_ruleactivation,
    reststroke_ruleremoval,
    reststroke_ruleversion,
    reststroke_teammanagerentry,
    reststroke_toolapprovalsentry,
    reststroke_toolmainargumententry,
    reststroke_toolmarkentry,
    reststroke_toolreview
FROM reststroke_app;

GRANT UPDATE (agent_id) ON reststroke_agentstateentry TO reststroke_app;
GRANT UPDATE (tool_id, group_id) ON reststroke_decisionrightentry TO reststroke_app;
GRANT UPDATE (group_id) ON reststroke_groupmembershipentry TO reststroke_app;
GRANT UPDATE (group_id) ON reststroke_teammanagerentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolapprovalsentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolmainargumententry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolmarkentry TO reststroke_app;
GRANT UPDATE (tool_id) ON reststroke_toolreview TO reststroke_app;

COMMIT;
```

If a statement fails, nothing applies: do not use the app role until the block passes.

On each audit table (the table of each model that cannot be changed), the app role gets SELECT and INSERT. It gets UPDATE only on the columns that a delete sets to null. When a tool, a group or an agent is deleted, Django runs an UPDATE: the audit records that cite it get a null link.

On every other table, the app role keeps the rights that the project needs.

The grant on the sequences serves the tables whose id is a `serial`, made by Django before 4.1 (for example in an older project). Django 4.1 and later make identity columns, which need no right on a sequence. USAGE does not allow `setval`, so the app role cannot set a sequence back.

## 3. Connect the project with the app role

The running project connects with the app role: set its login in the `DATABASES` setting of the project. Each command runs with the role of the table below.

| Command | Role | Reason |
| --- | --- | --- |
| `migrate` | The migration role | It creates and changes the tables. |
| `purge_audit` | The migration role | It deletes audit records, so the database refuses it to the app role ([Remove the old audit records](personal-data.md#remove-the-old-audit-records), [Run the scheduled jobs](scheduled-jobs.md#purge_audit)). |
| `expire_calls`, `empty_content` | The app role | Neither changes nor deletes an audit record. |

## 4. Run the grants again after each migrate

After each `migrate` that adds a table or a column, run the block of step 2 again, as the migration role. Do not run the `CREATE ROLE` of step 1 again. A grant covers only the tables that exist when it runs: ["`ALTER DEFAULT PRIVILEGES` ... does not affect privileges assigned to already-existing objects"](https://www.postgresql.org/docs/current/sql-alterdefaultprivileges.html).

## Check that it works

Connected as the app role, run a delete that matches no row:

```sql
DELETE FROM reststroke_auditentry WHERE false;
```

PostgreSQL answers `ERROR:  permission denied for table reststroke_auditentry`. With a wrong grant, the delete still removes no row, because no row matches. Then make a call wait, decide it in the {term}`inbox`, and check that the call is forwarded.

## Limits

- The migration role and a superuser keep every right on the audit. The recipe protects against the app role, not against a person who holds the migration role ([The technical team](../explanation/security-model.md#the-technical-team)).

## See also

- [Run the scheduled jobs](scheduled-jobs.md): the commands of step 3 and their schedule.
- [Personal data and retention](personal-data.md): what the audit keeps, and how long.
