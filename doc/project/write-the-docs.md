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
| Contribute | The maintainers of the code | How it is built, the map of the code, the guide to add a rule type, this page, [the list of the diagrams](../diagrams/README.md) and the decision records |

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
    - in a decision record, only for a decision about a flow;
    - on [the list of the diagrams](../diagrams/README.md), each one, with its question, its page, what makes it false and how to export it.

    All stay draw.io. A tall diagram fills more than one screen.

    A diagram follows these rules, so that the docs and the product look like one thing. The colours are those of the pages of a call (`src/reststroke/static/reststroke/pages.css`):

    | Part | Fill | Text | Border |
    |---|---|---|---|
    | Agent program | `#fbf3c4` | `#1a1e23` | 2 px |
    | Gate | `#1a1e23` | `#ffffff` | 2 px |
    | reststroke | `#ffffff` | `#1a1e23` | 4 px |
    | Person | `#0a4d9c` | `#ffffff` | 2 px |
    | Tool server, CI, a step that runs by itself | `#eceff0` | `#1a1e23` | 2 px |
    | Outside your control (the AI provider) | `#ffffff` | `#1a1e23` | dashed |
    | Refusal | `#ffffff` | `#ae1218` | `#ae1218` |

    - Colour is never the only sign ([WCAG 2.2, 1.4.1](https://www.w3.org/TR/WCAG22/#use-of-color)): each box names its part, and a refusal has the word "refused" or its code. Arrows, and all borders except the one of a refusal, are `#1a1e23`, which has a contrast above 3 on white ([WCAG 2.2, 1.4.11](https://www.w3.org/TR/WCAG22/#non-text-contrast)).
    - Arrows are strictly horizontal or vertical, with a fixed exit point and entry point at the same x or y. A path that turns uses right angles. A solid arrow is a request and a dashed one is its answer; the page, a small legend or the labels say so. Two arrows, not one with two heads, because each direction carries something else.
    - A label never touches a line or a box: it keeps at least 10 px of space on each side. It has at most 6 words, and a box has at most 20, because a longer text belongs to the page.
    - A diagram is at most 1,100 px wide, with text of 20 px or more, so that the text keeps about 13 px on a docs page of 750 px.
    - Square corners; no shadow, gradient or icon. A white background, and no second version for dark mode, because it would double each pair to maintain.
    - Words: agent program, gate, reststroke, person who decides, tool server. The pictures of the README use shorter ones (agent, your tools), because its reader has not met these words yet.
    - The alternative text says in at most 155 characters what the picture is ([Google style guide](https://developers.google.com/style/images)). The page gives the facts of the picture as text or as a table ([W3C, complex images](https://www.w3.org/WAI/tutorials/images/complex/)).
    - Before a commit, open the exported PNG at full size and look at each arrow and each label: no script sees a label on a line.
17. The text names the product "reststroke", on every page and in the README, and no other name. The reader meets one name, the name of the package.
18. A page, a docstring and a comment cite no issue, pull request or ticket number, and no link to one of this repository. A number tells the reader nothing, and git and the tracker hold the history. Only the changelog keeps its links to the pull requests and the commits. A test checks it.
19. A Python role uses the short form (`` {py:class}`~reststroke.models.CallRight` ``), with at most one role for each fact. The full dotted path makes long lines, and the link stays.
20. The text gives the English label of a button or a field. When the French label helps, it goes in one table at the end of the page, written with the directive `french-labels` of `doc/conf.py`: one English label on each line, as the catalog `src/reststroke/locale/fr/LC_MESSAGES/django.po` has it, and the build writes the French text from the catalog. To add a label, add its line; the build fails and names a label that the catalog lacks, or that has two French texts. A line `label :: context` picks one of two, by its context or by its msgid. Write a variable as the catalog does (`%(status)s`); it shows as `...`. The first letter may be a capital. A label in brackets doubles the length of each sentence.
### Clips

21. A clip is a short video of the running demo, with one idea and the screens of one role. It shows real pages and output. Its files are in `doc/clips/`, and a page shows it with the directive `clip` of `doc/conf.py`. The maintainer keeps the script that films it outside this repository.
    - Pages: the README and the home page of this site show the whole story, in the same clip. A how-to page has at most one, next to its steps. Other pages have none, because a reader cannot scan a clip.
    - Length: 30 seconds at most, because people do not finish a longer video.
    - Formats: two files for each clip, filmed apart. The narrow one (`<name>.narrow.mp4`, a window made for a phone, shown at 480 px at most) is for a phone and a narrow window. The wide one (`<name>.wide.mp4`, a computer window) is for a computer, at the width of the text. The directive `clip` makes the browser load one of the two, and the build fails and names a missing file. The README shows both as GIFs of under 5 MB in a `<picture>`: the narrow one under 768 px, the wide one otherwise. PyPI keeps only the `<img>`, so it shows the wide one.
    - Picture: one scale, with no zoom or crop. A number on the page ("All 3") agrees with the picture.
    - Moves: a change of place on one page (a long list, a form, a section further down) is a scroll that the viewer sees. A cut is only for a change of page or of person, because a cut inside a page makes the viewer lose the place.
    - Labels: about five short ones, each in an empty strip above the page, never on the page: a label covers no text, button, icon or field, because a label on the page hid words. The strip is not a band of subtitles, so it holds one short label at a time. No label repeats the page.
    - Language: the demo runs whole in one language, English or French (`DEMO_LANGUAGE` in `demo/README.md`). The clips are filmed in English, with the English screens, data and typed text, as in the page.
    - Agent: the clip says "the agent". It names no AI model and does not claim that one plays. `demo/README.md` says who plays each scene.
    - Controls: on this site, a clip is a `<video controls>` that does not start alone. A moving picture of more than 5 seconds needs a way to stop it ([WCAG 2.2, 2.2.2](https://www.w3.org/TR/WCAG22/#pause-stop-hide)). The README shows GIFs under 5 MB each, because they load with the page, and a link to the video: PyPI removes a `<video>`.
    - Text: the text next to the clip says the same, for a person who cannot see it ([WCAG 2.2, 1.2.1](https://www.w3.org/TR/WCAG22/#audio-only-and-video-only-prerecorded)).
    - Change: a pull request that changes a screen, a label or a demo text of a clip says so in its description. If the clip shows an action that no longer exists, the same pull request removes the clip. Otherwise the maintainer films it again before the next release and checks its text. An old screen makes the reader doubt the rest. PyPI keeps the clip of a published version: the release points each image of its README to the tag.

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
