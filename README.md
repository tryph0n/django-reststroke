# django-reststroke

*Agent actions rest until a human lets them play.*

Accept or refuse each tool call of an AI agent before it goes out, by a rule or by a person, in Django, and audit every decision.

Named after the rest stroke, the gypsy jazz picking technique Django Reinhardt used: the pick comes to rest on the next string before the note moves on.

**Status:** in development. Not ready for use.

[![Documentation status](https://app.readthedocs.org/projects/django-reststroke/badge/?version=latest)](https://django-reststroke.readthedocs.io/) Documentation: <https://django-reststroke.readthedocs.io/>

## How a tool call passes

Only the gate holds the tool keys and reaches the tool servers. A check or a rule answers each call at once, or a person decides it before its deadline; past the deadline, the call gets no. reststroke checks the call and the rights again before the gate sends an accepted call to its tool.

![Activity diagram of the path of one tool call, with one lane for each part and the key that each part holds](https://raw.githubusercontent.com/tryph0n/django-reststroke/main/doc/diagrams/call-path-activity.drawio.png)

## Development

The developer guide is in [CONTRIBUTING.md](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md).
