# Tell the persons who decide

Without a message, a waiting call is seen only in the {term}`inbox` or the admin, and gets "no" at its {term}`deadline` if nobody decides it. This page connects your receiver to the signals, so that the {term}`persons who decide <person who decides>` get your message: an email, a chat line or a ticket.

## Before you start

- A Django project with reststroke: [Install in your project](../getting-started/install.md).
- A way to send the message from Django, for example an email backend ([Django, Sending email](https://docs.djangoproject.com/en/6.1/topics/email/)).
- The address of your site, in a setting of your project: `SITE_URL = "https://reststroke.example.com"` in the example, with no final slash. A receiver has no request, so it cannot find the address itself.
- For the {term}`reminder` and the refusal at the deadline: the cron line of `expire_calls` ([Run the scheduled jobs](scheduled-jobs.md#quick-start-with-cron)). Without it, no reminder goes.

## 1. Write a receiver

Put the receiver in a module of your app, for example `yourapp/notifications.py`:

```python
from django.conf import settings
from django.core.mail import send_mail
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from reststroke.rights import deciders_of
from reststroke.signals import EVENT_CALL_WAITING, call_waiting, persons_wanting


@receiver(call_waiting)
def tell_the_deciders(sender, call_id, server, tool, deadline, **kwargs):
    wanted = persons_wanting(deciders_of(call_id), EVENT_CALL_WAITING)
    addresses = [user.email for user in wanted if user.email]
    link = settings.SITE_URL + reverse("reststroke_inbox:decision", args=[call_id])
    if addresses:
        send_mail(
            f"A call to {server}/{tool} waits for a decision",
            f"Decide it before {timezone.localtime(deadline):%Y-%m-%d %H:%M}: {link}",
            None,
            addresses,
        )
```

The signal gives the deadline in UTC. `timezone.localtime()` gives the hour in the time zone of the project, as the inbox shows it.

Then import the module in the `ready()` method of your app config, so that Django connects the receiver when the project starts:

```python
from django.apps import AppConfig


class YourAppConfig(AppConfig):
    name = "yourapp"

    def ready(self):
        from yourapp import notifications
```

Each call that starts to wait now sends an email to the persons that {py:func}`~reststroke.rights.deciders_of` gives, if they want the event and have an address. These are the active members of the groups whose right covers the call now; a {term}`superuser` outside these groups gets no email. reststroke sends no message itself: your receiver does.

The link opens the page of the call, after the person signs in. Put no argument and no text of the agent in a message, also when the receiver reads the call itself. They stay in the database ([Other paths of content](host-advice.md#other-paths-of-content)).

## 2. Choose the signal for each need

Connect a receiver to each signal that your need asks for. The entry of each signal in the API reference says when it goes, what it gives and which calls get none.

| Need | Signal | Setting that changes it |
| --- | --- | --- |
| Tell the persons who decide that a call waits | {py:data}`~reststroke.signals.call_waiting` | None |
| Remind them before the deadline | {py:data}`~reststroke.signals.call_deadline_near` | [`RESTSTROKE_REMINDER_SECONDS`](../reference/settings.md#reststroke_reminder_seconds) |
| Tell them that a call ended with "no", for example that nobody decided in time | {py:data}`~reststroke.signals.call_refused` | [`RESTSTROKE_REFUSAL_SIGNAL`](../reference/settings.md#reststroke_refusal_signal) |
| Watch the requests of a gate that the arrival refuses before a call exists | {py:data}`~reststroke.signals.request_refused` | [`RESTSTROKE_REFUSAL_SIGNAL`](../reference/settings.md#reststroke_refusal_signal) |

A receiver of {py:data}`~reststroke.signals.call_deadline_near` is written like the one of step 1, with that signal and its event.

A receiver of {py:data}`~reststroke.signals.call_refused` can tell the persons who decide that nobody decided in time. {py:func}`~reststroke.rights.deciders_of` also gives them for a call that no longer waits. It need not tell the {term}`requester`, because the agent already gets the answer.

## 3. Keep the persons who want the event

Each person chooses the events for which they want a message, their {term}`notification choice`: "every event", or a list of events, which can be empty. The events are a call that starts to wait, the reminder, and each refusal code that {py:data}`~reststroke.signals.call_refused` can give. A person who stored no choice wants those of {py:data}`~reststroke.signals.DEFAULT_EVENTS`.

Before the receiver sends, it passes the persons and the event to {py:func}`~reststroke.signals.persons_wanting`, and sends only to those that it gives. A receiver that does not ask it sends to each person, whatever their choice.

A person sets a choice on the tab "Notifications" of the inbox, staff or not. Each active staff person can also use the admin page "Notification choices", from the admin index, with no permission on the model. These persons may set a choice:

| Person | Whose choice they set |
| --- | --- |
| Each active person who signs in | Their own |
| A {term}`team manager` ("Team managers" in the admin) | Also that of each member of the team |
| An active superuser | That of every person |

Both pages list and offer only these persons, and nobody else can see or change a choice, also with the model permissions of the admin. The inbox page shows the hidden characters of each name as visible escapes.

## 4. Keep the receiver fast

Hand slow work, such as the send of an email, to a queue, or do it in a thread. The place that sends a signal waits for its receivers; the entry of each signal says where it runs.

- In the request of the gate, the gate waits at most [`time_limit`](../reference/gate-config.md#the-time-limits) seconds, 5 by default. After it, the agent gets "no", while reststroke keeps the call pending.
- A refusal of several calls waits for the receivers of {py:data}`~reststroke.signals.call_refused` once for each call, up to 100 times in one request.
- A receiver of {py:data}`~reststroke.signals.request_refused` that does more work for some codes makes the answer slower for them. Move that work out of it too.

## 5. Test the receiver

Wrap the code of your test that makes a call wait in `captureOnCommitCallbacks(execute=True)`:

```python
from django.core import mail
from django.test import TestCase


class TellTheDecidersTests(TestCase):
    def test_a_waiting_call_mails_the_deciders(self):
        with self.captureOnCommitCallbacks(execute=True):
            ...  # make a call that waits for a person
        self.assertEqual(len(mail.outbox), 1)
```

In a `TestCase`, nothing commits, so the callbacks of `transaction.on_commit()` never run and no signal goes without this block. With pytest-django, the fixture `django_capture_on_commit_callbacks` does the same.

## What only your host can tell

reststroke cannot know these, so write them for your persons, as a short list:

- who decides when a person is absent;
- how fast to answer a call;
- whom to call in doubt or in an incident.

Put the list in the message, or behind the link "Help" of the inbox: a template of your project overrides the block `help` of `reststroke/base.html` and puts your own link there ([Blocks of `reststroke/base.html`](../reference/public-api.md#blocks-of-reststrokebasehtml)). Start the block with `{{ block.super }}`: it keeps the link to the help page of reststroke, which says how to judge a call. Give your link another name than "Help".

Write your own list, not a copy of this page, because a copy goes false after an upgrade.

## Check that it works

1. Make an agent call a tool whose call waits for a person ([Run the gate and add an agent](gate-and-agent.md)). Each member of a group that may decide it, who wants the event, gets your message. A superuser outside these groups gets none. With the console email backend, it shows in the output of the server.
2. After the time of the reminder, run `python manage.py expire_calls`. Its output line counts the reminders that it sent, and the same persons get the reminder.

## Limits

- A rule activated later can raise the {term}`sensitivity level` of a call that waits, and a right can change after its arrival. No new {py:data}`~reststroke.signals.call_waiting` goes then, so the persons who may decide the call now can differ from those whom the message reached.
- When each person who may decide a call turned the event off, a receiver that asks {py:func}`~reststroke.signals.persons_wanting` tells nobody. The call still gets "no" at its deadline if nobody decides it.
- A choice does not turn on a signal that [`RESTSTROKE_REFUSAL_SIGNAL`](../reference/settings.md#reststroke_refusal_signal) or [`RESTSTROKE_REMINDER_SECONDS`](../reference/settings.md#reststroke_reminder_seconds) turned off.
- A process that stops between the commit and the receivers sends no message. The call still waits in the inbox, and gets "no" at its deadline if nobody decides it. Its reminder mark is stored at the commit, so `expire_calls` sends no second reminder for it.
- The reminder mark is not part of the {term}`fingerprint`: a call that got its reminder is accepted with the fingerprint that the person saw.

## See also

- The signals and their values: {py:mod}`reststroke.signals` in the API reference.
- [Decide calls in the inbox](decide-calls-in-the-inbox.md): the tab "Notifications", as a person who decides sees it.
- [The receivers of the demo](https://github.com/tryph0n/django-reststroke/blob/main/demo/billing/notifications.py), for {py:data}`~reststroke.signals.call_waiting`, {py:data}`~reststroke.signals.call_deadline_near` and {py:data}`~reststroke.signals.call_refused`, connected in `ready()`.
