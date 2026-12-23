# Run the scheduled jobs

reststroke runs nothing by itself, and it recommends no scheduler: you choose the tool that runs these commands (cron, a scheduler app of your project, a service of your platform). The list `reststroke.scheduled_jobs.SCHEDULED_JOBS` holds each command that needs a schedule, so that a scheduler app can create the jobs from it (see [Public API](../reference/public-api.md#python-names)).

| Job | Needed | Advised frequency | Margin |
| --- | --- | --- | --- |
| `expire_calls` | always | 1 minute | 10 minutes |
| `purge_audit` | when `RESTSTROKE_AUDIT_RETENTION_DAYS` is set | 1 day | 1 day |
| `empty_content` | when `RESTSTROKE_CONTENT_RETENTION_DAYS` is set | 1 day | 1 day |

A setting counts as set when your settings have it, whatever its value: a run with a wrong value ends with an error that names the setting. A run with the setting unset does nothing and ends with an error, so a job that is not needed needs no schedule.

The margin is how long after its advised frequency a job still counts as on time. The admin warns that a job is late when its last successful run started longer ago than its frequency plus its margin. The margin follows the job:

- `expire_calls` counts its delays in hours (the deadline of a call, the delay of an outcome, the reminder), so ten minutes of margin is enough.
- `purge_audit` and `empty_content` cut at midnight, by whole days, so a run that misses a day does the work of that day at the next run: one day of margin.

## `expire_calls`

It moves the calls past their deadline to "expired", gives the late outcomes "unknown" and sends the reminders: see [Install in your project, step 6](../getting-started/install.md#6-expire-the-calls-and-send-the-reminders-every-minute). Without it, a waiting call gets no reminder and a call past its deadline keeps the status "pending" in the database. With cron, add this line with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py expire_calls >> /path/to/expire_calls.log 2>&1
```

This line runs the demo project of a clone of the repository. cron starts the command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/expire_calls.log 2>&1` keeps the summary line and the errors. In another project, use its `manage.py` and its environment file. The demo in Docker runs the command in its `scheduler` service (`compose.yaml`).

## `purge_audit`

It removes the audit records older than the retention that you set: see [Remove the old audit records](operator-tasks.md#remove-the-old-audit-records). With cron, for example at 03:00:

```
0 3 * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py purge_audit >> /path/to/purge_audit.log 2>&1
```

## `empty_content`

It empties the content of the finished calls older than the retention that you set, and keeps the calls and the audit: see [Empty the content fields](personal-data.md#empty-the-content-fields). With cron, for example at 03:30:

```
30 3 * * * cd /path/to/django-reststroke && /path/to/uv run --locked --env-file .env python demo/manage.py empty_content >> /path/to/empty_content.log 2>&1
```

The lines above are examples of cron, not a recommendation of it.
