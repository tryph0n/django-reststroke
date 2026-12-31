# Run the scheduled jobs

reststroke runs nothing by itself: you choose the tool that runs its commands, for example cron, a scheduler app or a service of your platform. This page gives the lines for cron first, then what each job does and how reststroke records its runs.

## Quick start with cron

Add these lines with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py expire_calls >> /path/to/expire_calls.log 2>&1
0 3 * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py purge_audit >> /path/to/purge_audit.log 2>&1
30 3 * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py empty_content >> /path/to/empty_content.log 2>&1
```

The lines above are examples of cron, not a recommendation of it: reststroke recommends no scheduler.

cron starts each command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/<job>.log 2>&1` keeps the summary line and the errors.

Leave out the line of a job that you do not need, as the table below says: its run would end with an error. After a minute, `/path/to/expire_calls.log` holds a line `Expired calls: ..., unknown outcomes: ..., reminders: ...`.

## Which jobs to run

The list `reststroke.scheduled_jobs.SCHEDULED_JOBS` holds each command that needs a schedule, so that a scheduler app can create the jobs from it (see [Public API](../reference/public-api.md#scheduled-jobs)).

| Job | Needed | Advised frequency | Margin |
| --- | --- | --- | --- |
| `expire_calls` | always | 1 minute | 10 minutes |
| `purge_audit` | when `RESTSTROKE_AUDIT_RETENTION_DAYS` is set | 1 day | 1 day |
| `empty_content` | when `RESTSTROKE_CONTENT_RETENTION_DAYS` is set | 1 day | 1 day |

A setting counts as set when your settings have it, whatever its value. A run with a wrong value ends with an error that names the setting. A run with the setting unset does nothing and ends with an error, so a job that is not needed needs no schedule.

The margin is how long after its advised frequency a job still counts as on time. The admin warns that a job is late when its last successful run started longer ago than its frequency plus its margin. The margin follows the job:

- `expire_calls` counts its delays in hours (the {term}`deadline` of a call, the delay of an outcome, the {term}`reminder`), so ten minutes of margin is enough.
- `purge_audit` and `empty_content` cut at midnight, by whole days. A run that misses a day does the work of that day at the next run: one day of margin.

## `expire_calls`

Each run does four things (see [Install in your project](../getting-started/install.md#expire-calls-and-send-reminders-every-minute)):

- it refuses the {term}`open calls <open call>` of an agent whose key ended;
- it moves the calls past their deadline to "expired";
- it gives the late outcomes "unknown";
- it sends the reminders.

Without this job, a waiting call gets no reminder, and a call past its deadline keeps the status "pending" in the database.

The pass leaves a call to the next run, a minute later, when another transaction holds it. It does the same when the requester has a save in progress that changes a unique field, such as a rename. The pass never waits for such a row, so it cannot deadlock with the page of a user.

## `purge_audit`

It removes the audit records older than the retention that you set: see [Remove the old audit records](personal-data.md#remove-the-old-audit-records). A host whose app connects with a [database role that cannot change the audit](audit-database-role.md) runs it with the migration role.

## `empty_content`

It empties the content of the finished calls older than the retention that you set. It keeps the calls and the audit: see [Empty the content fields](personal-data.md#empty-the-content-fields).

## Reference

### The history of the runs

Each run of a job of the list adds one row to a history in the database (the model `ScheduledJobRun`). The command records its own runs, because every scheduler runs the command and reststroke cannot read the records of a scheduler.

A row holds these fields, under these names in the admin:

| Field | What it holds |
| --- | --- |
| job | The name of the command, as text, so that the rows of a command that a later release removes stay readable. |
| start | The start of the run, written and committed before the work. |
| end | The end of the run; empty while the run works. |
| result | "succeeded" or "failed"; empty while the run works. |
| removed or emptied | The records that `purge_audit` removed, also when it failed after some batches, or the calls that `empty_content` emptied. |
| error | The error text of a failed run, at most 500 characters. |

The field "removed or emptied" is empty for `expire_calls` and for a run that failed before any count. A 0 there would say that it removed nothing.

The error text is the message of an error whose whole text reststroke writes (the setting errors of `purge_audit` and `empty_content`). For any other error, it holds only the class names of the error and of its cause: a database error can quote row values. The whole error stays in the output of the run, which your scheduler keeps.

An exception of the work, `KeyboardInterrupt` and `SystemExit` included, gives "failed" and an end, and the command ends with that exception as before. A run that cannot write its row at its start does no work and ends with an error.

A run that cannot write its end ends with the error of that write, and its row keeps no end. The error of the work stays in the output, above it. A row with no end is never a success.

`purge_audit` removes the rows that started before its cut, except the last successful run of each job, which the late warning reads.

Limits:

- A run stopped with no Python exception (SIGKILL, SIGTERM, a crash) keeps a row with no end. The command installs no signal handler: one would replace the handler of a scheduler app that runs the command in its own process.
- A run inside a transaction of its caller loses its row when that transaction rolls back.
- Two runs of one job at the same time add two rows.
- With a retention of 0 days, a run that started before midnight and still works when the {term}`purge` passes loses its row. Its end write then fails, so a successful run ends with an error. With the advised purge time this needs a run of hours.
- With no audit retention, nothing removes the history: it grows by about 1,440 rows a day.

### The history and the late warning in the admin

The admin lists the history under "Scheduled job runs", newest first, with a filter on the job and on the result. A run with no end shows "running, or stopped before its end", because it may still work or may have been killed. Nobody adds, changes or deletes a row there, superusers included: a history that can change proves nothing.

Each list page of the reststroke admin, and its app page, shows at the top one line for each needed job that is late. The line has a link "See its runs" to the history of that job, and its text follows the case:

| Case | Line |
| --- | --- |
| A late job that had a successful run | "Since `<time>`, the scheduled job `expire_calls` has had no successful run.", in the time zone of the project. The time comes first, so that a time that ends with "p.m." does not meet the period of the sentence |
| A needed job with no successful run yet | "The scheduled job `expire_calls` has had no successful run yet." |
| A job that is not needed (its setting is unset) | No line |

A job is late when the start of its last successful run is older than its advised frequency plus its margin. Runs that failed or have no end do not count. The warning reads only the history, so a new job of the list is watched with no other change.

Only a person with the view permission of the history, `reststroke.view_scheduledjobrun`, sees the history and the warning; a superuser has it. Django's permissions decide this, as for each page of the admin. A person who decides calls with no such permission sees no warning.

Limits:

- The home page of the admin shows no warning, because a library that ships `admin/index.html` takes this page from the host.
- A needed job with no successful run yet shows the warning until its first one, also when its scheduler is right. This happens after a new install, an upgrade that adds the job, or when you set its setting. A daily job can show it for up to a day.
- A run against another database alias writes its row there, so this database still shows the job late, which is true.
