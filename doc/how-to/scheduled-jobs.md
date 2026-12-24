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

## The history of the runs

Each run of a job of the list adds one row to a history in the database (the model `ScheduledJobRun`). The command records its own runs, because every scheduler runs the command and reststroke cannot read the records of a scheduler. A row holds:

- the job, as the name of its command in text, so that the rows of a command that a later release removes stay readable;
- the start, written and committed before the work, and the end;
- the result, "succeeded" or "failed" (empty while the run works);
- the count of the rows removed or emptied: the records that `purge_audit` removed, also when it failed after some batches; the calls that `empty_content` emptied; none for `expire_calls`, and none for a run that failed before any count, because 0 would say that it removed nothing;
- the error text of a failed run.

The error text, at most 500 characters, is the message of an error whose whole text reststroke writes (the setting errors of `purge_audit` and `empty_content`). For any other error it holds only the class names of the error and of its cause, because a database error can quote the values of a row. The whole error stays in the output of the run, which your scheduler keeps.

An exception of the work, `KeyboardInterrupt` and `SystemExit` included, gives "failed" and an end, and the command ends with that exception as before. A run that cannot write its row at its start does no work and ends with an error. A run that cannot write its end ends with the error of that write, and its row keeps no end; the error of the work stays in the output, above it. A row with no end is never a success. `purge_audit` removes the rows that started before its cut, except the last successful run of each job, which the late warning reads.

Limits:

- A run stopped with no Python exception (SIGKILL, SIGTERM, a crash) keeps a row with no end, because the command installs no signal handler: one would replace the handler of a scheduler app that runs the command in its own process.
- A run inside a transaction of its caller loses its row when that transaction rolls back.
- Two runs of one job at the same time add two rows.
- With a retention of 0 days, a run that started before midnight and still works when the purge passes loses its row; its end write then fails, so a successful run ends with an error. With the advised purge time this needs a run of hours.
- With no audit retention, nothing removes the history: it grows by about 1,440 rows a day.

## The history and the late warning in the admin

The admin lists the history under "Scheduled job runs", newest first, with a filter on the job and on the result. A run with no end shows "running, or stopped before its end", because it may still work or may have been killed. Nobody adds, changes or deletes a row there, superusers included: a history that can change proves nothing.

The top of the app page of reststroke and of each list page of its admin shows one line for each needed job that is late: "The scheduled job `expire_calls` has had no successful run since `<time>`." (the time in the time zone of the project), or "... has had no successful run yet." for a job with no successful run, with a link "See its runs" to the history of that job. A job is late when the start of its last successful run is older than its advised frequency plus its margin. Runs that failed or have no end do not count. A job that is not needed (its setting is unset) shows no line. The warning reads only the history, so a new job of the list is watched with no other change.

Only a person with the view permission of the history (`reststroke.view_scheduledjobrun`; a superuser has it) sees the history and the warning, as Django's permissions decide for each page of the admin. A person who decides calls with no such permission sees no warning.

Limits:

- The home page of the admin shows no warning, because a library that ships `admin/index.html` takes this page from the host.
- A needed job with no successful run yet shows the warning until its first one, also when its scheduler is right: after a new install, an upgrade that adds the job, or when you set its setting. A daily job can show it for up to a day. A run against another database writes its row there, so this database still shows the job late, which is true.

## `expire_calls`

It refuses the open calls of an agent whose key ended, moves the calls past their deadline to "expired", gives the late outcomes "unknown" and sends the reminders: see [Install in your project, step 6](../getting-started/install.md#6-expire-the-calls-and-send-the-reminders-every-minute). Without it, a waiting call gets no reminder and a call past its deadline keeps the status "pending" in the database. With cron, add this line with `crontab -e`, with your paths (`command -v uv` gives the path of uv):

```
* * * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py expire_calls >> /path/to/expire_calls.log 2>&1
```

A call that another transaction holds, such as a decision, is left to the next run, and so is a call whose requester has a save in progress that changes a unique field of the person, such as a rename: the pass takes a lock on the person row without waiting, so it never deadlocks with the page of a user. The call keeps its status until the next run, a minute later, and a pending call past its deadline can still be refused but not accepted in the meantime.

cron starts the command with almost no environment variables and keeps no output. `--env-file .env` loads the variables of the app, and `>> /path/to/expire_calls.log 2>&1` keeps the summary line and the errors.

## `purge_audit`

It removes the audit records older than the retention that you set: see [Remove the old audit records](operator-tasks.md#remove-the-old-audit-records). A host whose app connects with a [database role that cannot change the audit](host-advice.md#a-database-role-that-cannot-change-the-audit) runs it with the migration role. With cron, for example at 03:00:

```
0 3 * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py purge_audit >> /path/to/purge_audit.log 2>&1
```

## `empty_content`

It empties the content of the finished calls older than the retention that you set, and keeps the calls and the audit: see [Empty the content fields](personal-data.md#empty-the-content-fields). With cron, for example at 03:30:

```
30 3 * * * cd /path/to/your/project && /path/to/uv run --locked --env-file .env python manage.py empty_content >> /path/to/empty_content.log 2>&1
```

The lines above are examples of cron, not a recommendation of it.
