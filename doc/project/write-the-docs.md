# Write the docs

This page gives the rules for each page of this site, with the reason for each, and one layout for each kind of page. Read it before you write or change a page.

The rules follow one fact: most readers scan. They look for the step or the value that they need, and they skip the rest.

The build fails on a broken link inside the site or a missing glossary term. The [developer guide](https://github.com/tryph0n/django-reststroke/blob/main/CONTRIBUTING.md) gives its command.

## The three parts

The menu has three parts, one for each reader. Put a new page in the part of its reader, and name the part at the start of its caption.

| Part | Reader | Pages |
| --- | --- | --- |
| Use | The persons who decide calls, or see calls in their name | The page of the inbox |
| Install and connect | The team that installs and runs reststroke, and the developer who connects an agent | Getting started, how-to, explanation, reference, the changelog and the security policy |
| Contribute | The maintainers of the code | How it is built, the map of the code, the guide to add a rule type, this page and the decision records |

A part is a part of the menu, not a folder: no page changes its address, because the README, PyPI and the code of the gate link to it.

## The rules

Each rule gives its reason after it. Cite a rule by its number.

### Start with the point

1. Each page and each section starts with one or two sentences: what the reader gets, and when they need it. Most readers scan, and the first sentence is the one that they read most ([NN/g](https://www.nngroup.com/articles/how-users-read-on-the-web/)).
2. A paragraph has one idea and at most 3 sentences (about 60 words), with the point first. A long block of text stops a reader who scans ([Microsoft](https://learn.microsoft.com/en-us/style-guide/scannable-content/)).
3. A sentence has fewer than 26 words. A list of codes or cases goes in a list or a table, not in a sentence. Long sentences are hard to read.

### Procedures and code

4. A how-to page has these parts, in this order:
    - the task as the title, then a lead;
    - "Before you start" (1 to 3 bullets);
    - numbered steps;
    - "Check that it works";
    - the limits;
    - "See also".

    A how-to is a sequence for one goal ([Diataxis](https://diataxis.fr/how-to-guides/)).
5. A step has one action: a colon, the code, then the result. An optional step starts with "Optional:". The reader does the steps in order, and the result tells them that the step worked ([Google](https://developers.google.com/style/procedures)).
6. A getting-started page opens with a quick start: the shortest path that works, in copyable commands, on one screen. The details follow under "In detail". Most readers want a working result before the details.
7. The code comes first, then its explanation. Readers copy the code first.

### Tables, boxes and folds

8. A table holds 3 or more items that share their attributes (settings, signals, codes), with one sentence before it. A cell has about 25 words at most. The reader compares one column down the page.
9. A dropdown holds edge cases, reasons and long lists of exceptions, and its title says what is inside. A step, a required setting or a security warning is never in a dropdown. Most readers skip these details, so a folded step or warning is missed.
10. A `warning` is only for data loss, a security risk, or a call refused or blocked by mistake. A `note` is for a fact that changes a choice, and a section has at most 2 boxes. A page with many boxes hides the one that matters.
11. Tabs are only for real alternatives, of which the reader uses one (for example cron or a systemd timer). The reader then sees only their path.

### Links and facts

12. Each fact is in one place. A how-to says what to do and links the reference, which holds every case. Two copies of a fact go out of date.
13. The first use of a glossary term on a page links it with `` {term}`...` ``. Each setting links its anchor on the settings page, also in a table. The reader checks a word in one click, and a `{term}` that the glossary lacks fails the build.
14. A heading names a task or a topic in 8 words or fewer, with more than one paragraph under it. A heading that other pages link keeps its text, or each link to it follows in the same change, `README.md` and `demo/README.md` included. MyST makes the anchors from the heading text (`myst_heading_anchors = 3`), and the build does not check an absolute link.
15. A section of more than about 400 words is split or moves to its own page. So is a section of more than one screen with no list, table or code. A long section is a block that the reader skips.

### Diagrams, names and labels

16. Diagrams by kind of page:
    - none, or one picture of the result, on a getting-started page;
    - at most one small left-to-right flow on a how-to page, when the task crosses two or more machines or persons;
    - one landscape overview at the top of an explanation page;
    - none on a reference page (tables instead);
    - on a project page, optionally one pipeline diagram at the top (a list such as the map of the code has none);
    - in a decision record, only for a decision about a flow.

    All stay draw.io. A tall diagram fills more than one screen.
17. The text names the product "reststroke", on every page and in the README, and no other name. The reader meets one name, the name of the package.
18. A page, a docstring and a comment cite no issue, pull request or ticket number, and no link to one of this repository. A number tells the reader nothing, and git and the tracker hold the history. Only the changelog keeps its links to the pull requests. A test checks it.
19. A Python role uses the short form (`` {py:class}`~reststroke.models.CallRight` ``), with at most one role for each fact. The full dotted path makes long lines, and the link stays.
20. The text gives the English label of a button or a field. When the French label helps, it goes in one table at the end of the page, written with the directive `french-labels` of `doc/conf.py`: one English label on each line, as the catalog `src/reststroke/locale/fr/LC_MESSAGES/django.po` has it, and the build writes the French text from the catalog. To add a label, add its line; the build fails and names a label that the catalog lacks, or that has two French texts. A line `label :: context` picks one of two, by its context or by its msgid. Write a variable as the catalog does (`%(status)s`); it shows as `...`. The first letter may be a capital. A label in brackets doubles the length of each sentence.
### Clips

21. A clip is a short video of the running demo, with one idea and the screens of one role. It shows real pages and real output, and each cut is visible. Its files are in `doc/clips/`. The maintainer keeps the script that films it outside this repository.
    - Pages: the README and the home page of this site have the same clip, the whole story. A how-to page has at most one, next to the steps that it shows. No other page has one, because a reader cannot scan a clip.
    - Length: 30 seconds at most, because people stop a longer video before its end.
    - Picture: a narrow browser window, in one scale from start to end, with no zoom and no crop, because many people watch on a phone. A number on the page ("3 calls wait") agrees with what the picture shows.
    - Labels: about five short ones, on the page, each next to what it names. A band of subtitles takes room, and the eye must choose between it and the page. No label repeats what the page says, and no label hides what the scene is about.
    - Language: English screens, labels and typed text, as in the page around the clip. The data of the demo stay in French, and a label says what they mean.
    - Agent: the clip says "the agent". It names no AI model and does not claim that one plays. `demo/README.md` says who plays each scene.
    - Controls: on this site, a clip is a `<video controls>` that does not start alone. A moving picture of more than 5 seconds needs a way to stop it ([WCAG 2.2, 2.2.2](https://www.w3.org/TR/WCAG22/#pause-stop-hide)). The README shows a GIF, because PyPI removes a `<video>`, and a link under it opens the video. The GIF is smaller than 5 MB, because it loads with the page, also on a phone.
    - Text: the text next to the clip says the same thing as the clip, for a person who cannot see it ([WCAG 2.2, 1.2.1](https://www.w3.org/TR/WCAG22/#audio-only-and-video-only-prerecorded)).
    - Change: a pull request that changes a screen, a label or a demo text of a clip says so in its description. The maintainer films the clip again before the next release, and checks its text. If the clip shows an action that no longer exists, the same pull request removes the clip. An old screen makes the reader doubt the rest. The PyPI page of a published version keeps its clip, because the release points each image of its README to the tag.

### The share image

22. `doc/clips/preview.png` is the picture that other sites show for a link to this project. Its file name and its address, `https://django-reststroke.readthedocs.io/en/latest/_static/preview.png`, never change, because pages outside this repository use them. The front matter of `doc/index.md` declares it.
    - Picture: 1200 x 630 pixels, smaller than 1 MB, on a solid background. No text is under 42 pixels high, and the 60 pixels on the left and on the right stay empty: many sites show it about 400 pixels wide, and some crop it.
    - Change: a pull request that changes a label, a colour or a demo text of the image says so in its description. The maintainer makes the image again before the next release, under the same name, and checks its `og:image:alt`. The maintainer keeps its source outside this repository.

## The forms, as the reader sees them

Each form below is one that the rules allow. Copy its source from this page.

A note, for a fact that changes a choice:

:::{note}
A call that the gate refuses at the entrance leaves no record in the inbox.
:::

A warning, for data loss, a security risk or a call blocked by mistake:

:::{warning}
`purge_audit` removes audit records for good. Run it with the retention that your host needs.
:::

A dropdown, for an edge case. The text stays in the page, folded:

:::{dropdown} Why a dropdown stays out of a step
A reader who scans skips a folded block. A step or a warning in it is missed.
:::

Tabs, for two ways to do one thing, of which the reader uses one:

::::{tab-set}
:::{tab-item} cron
Add one line to the crontab of the host user.
:::
:::{tab-item} systemd timer
Add a service unit and a timer unit.
:::
::::

A card, for an entry point to another page:

:::{card} Settings
:link: ../reference/settings
:link-type: doc

Each `RESTSTROKE_*` setting, with its default and its limits.
:::

A glossary link: the first use of {term}`deadline` on a page links it. A setting links its anchor: [`RESTSTROKE_DEADLINE_SECONDS`](../reference/settings.md#reststroke_deadline_seconds).

## The layouts

Each kind of page has one layout, with its parts in this order.

- Getting started: A lead, "Quick start" (copyable commands on one screen), "In detail", "Next".
- How-to: The parts of rule 4, in that order.
- Explanation: A lead, the overview diagram, one section for each question, "See also".
- Reference: A lead, then tables, one entry for each item with its own anchor. No steps.
- Decision record: A title that states the decision, a status table (Status, Date, The facts are on), and an "In short" list. Then Context, and Decision with one H3 for each decision and its "Why" bullets. Then "Options not chosen" as a table, Consequences as bullets, and the Evidence in a dropdown.
- Project page: A lead, the pipeline diagram (optional), then the sections.
