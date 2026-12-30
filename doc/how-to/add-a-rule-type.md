# Add a rule type

This guide is for a developer of reststroke. It adds a {term}`comparison` to the rules, that is a new way for a rule to compare one argument of a call. The example is the order comparison with bounds, the last one added.

[The comparisons](../reference/rules.md#the-comparisons) lists the five that exist. A host that only writes rules does not need this page: see [Write and activate rules](write-and-activate-rules.md).

A comparison is a value of {py:class}`~reststroke.models.RuleText.Comparison`, and `RuleText` is the one declaration of the text of a rule. The text in force (`RuleVersion`), the waiting text (`WaitingRuleText`) and the activation all take their fields from it. A field that you add there thus reaches each of them.

## 1. The rules that each type keeps

Each type keeps these rules, and each has its reason.

- **`_result` gives the answer for an absent argument and for a value that the type cannot read.** Evaluation, a rule on trial and `call_requirements()` all read it, so they agree ([The result of a rule on a call](../reference/rules.md#the-result-of-a-rule-on-a-call)).
  - An absent argument gives a match only on a rule text that gives requirements (`RuleText.gives_requirements()`). It thus holds a call for which a rule asks for more: it fails closed.
  - A value that the type cannot read gives "failure", not "no match": a guess could let a rule accept a call that it should not.
- **Each new field goes into `RuleText`.** The activation compares the fingerprint of the waiting text that the other person saw with the one of the waiting text now (`WaitingRuleText.text_fingerprint()`). The fingerprint covers each field of `RuleText.text_field_names()`, so a new field is covered with no change. A field kept elsewhere can change after the other person checked it.
  - A field of a type that `_canonical()` in `utils/fingerprint.py` cannot hold raises `TypeError`: the fingerprint never leaves a field out. Convert such a value in `RuleText._stored_values()`, before `_canonical()`, as it does for a `DecimalField` (plain digits, with `plain_decimal()`) and a `DateField` (its ISO text). Do not change `_canonical()`: the calls and the tools use it too. Write the value so that a text just saved and the same text read from the database give one text.
  - On a rule that gives a level or a number of approvals, a change of a new field counts as weaker. It then needs a superuser, unless `weaker_fields()` in `rules/weakening.py` says otherwise ([What a new text changes](write-and-activate-rules.md#what-a-new-text-changes)).
- **The other person sees each character of a text field.** A hidden character can make two different texts look the same. For a new free-text field, refuse it at save with `is_plain_text()` in `models/rules.py`, as `texts` does. Or add the field to `TYPED_BY_A_PERSON` in `models/rules.py`, so that `text_view()` and the admin pages show it as a visible escape.
- **A new type reads only a top-level argument** of the call, never a nested one.
- **Each field belongs to one comparison, and the check of the rule text refuses a field that the comparison does not use.** A field with no effect misleads the other person who reads the text at the activation.
  - The check of "exact" returns early, so a check of your fields placed after that return misses the "exact" rules. For this reason, `_comparison_errors` runs `_bound_errors` before it.
- **The form that the type reads is strict, because a tool may read the same text in another way.** [The reading of a number](../reference/rules.md#the-reading-of-a-number) gives the form of the example and why a leading zero fails. `_NUMBER_TEXT` in `rules/evaluation.py` holds it.
  - `Decimal()` alone also reads `" 12 "`, `"1_000"`, `"+5"`, `"5e1"`, `"NaN"` and the digits of other scripts, so it does not decide the form.
  - A float is read through `Decimal(repr(value))`, because `0.1 > Decimal("0.1")` is true: a float is compared by its exact binary value.
  - Use `re.fullmatch`: `re.match` with `$` also accepts a final newline.

## 2. The places to change

Change these places in this order.

| Step | File | Change |
| --- | --- | --- |
| 1. Declare the comparison and its fields | `models/rules.py` | A value of `RuleText.Comparison`, its text marked `pgettext_lazy("rule", ...)`, and the new fields of `RuleText`, each with a `help_text` that names its comparisons |
| 2. Add the migration | A new file in `migrations/` | Each new field on `WaitingRuleText` and `RuleVersion`, since `RuleText` is abstract. Empty by default, so that an existing rule keeps its text. A new comparison also changes the choices of the field `comparison` on both models |
| 3. Check the rule text | `models/rules.py`, `RuleText._comparison_errors` | Refuse what the type needs and what it does not use. The admin form runs `WaitingRuleText.clean()`, so no other check is needed |
| 4. Evaluate the comparison | `rules/evaluation.py` | `_result` returns "match", "no match" or "failure" for a rule and the arguments of a call; `_matches` holds the comparison of a text |
| 5. Look at the admin pages | `admin/rules.py` | Check how the page writes the type of your field. A new field shows with no change: the form and the activation page read `RuleText.text_field_names()`, and the fingerprint covers it. A free-text field also needs a guard against hidden characters (section 1) |
| 6. Add the tests | `tests/` | Tests at the lowest level that fails for a bug, and the new fields in `TEXT_FIELDS` of `tests/rules.py` |

Write the migration with the settings of the tests. It needs no database:

```sh
POSTGRES_HOST=/nonexistent uv run --locked --no-env-file django-admin makemigrations reststroke --name <name> --pythonpath tests --settings testproject.settings
```

A warning on the migration history is normal without a database.

Run `uv run --locked ruff format` once on a new migration. The example changed these places:

1. It adds `AT_MOST`, `AT_LEAST`, `BETWEEN`, the group `NUMBER_COMPARISONS`, and the two `DecimalField`s `lower_bound` and `upper_bound`.
2. It adds the two fields to both models.
3. `_number_errors` asks for an argument name and the bounds that the comparison uses, with a lower bound not above the upper one. It refuses a value, texts and "does not match", and `_bound_errors` refuses a bound that the comparison does not use.
4. It reads the argument with `_number`, gives "failure" when it is not a number, and `_in_bounds` decides.
5. A `DecimalField` was written with the decimal comma of the language on a French page, and the form could not read it back. So `plain_decimal()` in `utils/decimals.py` writes a number as plain digits, for the pages and for the fingerprint; another type of field may need the same care.
6. `tests/test_rule_bounds.py` checks the text and the result for each value, through `evaluate_rules`. `tests/test_rule_bounds_admin.py` takes the bounds through the form, the pages and the activation, and checks the error of a bound that is not a number.

## 3. Decide if the type may have the effect "accept"

An "accept" rule lets a call pass with no person. A type may have the effect "accept" only if a match proves that the person who read the rule means to accept the argument.

Ask: does the rule cover only values that its text shows? If it also covers values far from what the text shows, the check of the rule text refuses the effect "accept".

Two cases exist:

- **"Ends with" never accepts.** `_comparison_errors` refuses the effect "accept" on this comparison. A "refuse" rule on it stays safe, because a call that it misses goes on to the other rules.
  - A text can end with an allowed text and still name another place ([Rules on one argument](../explanation/security-model.md#rules-on-one-argument)).
  - A tool can read a text in another way than reststroke does.
- **"Between" can accept; "at most" and "at least" cannot.** `_number_errors` allows the effect "accept" only with "between", for the reason in [The comparisons](../reference/rules.md#the-comparisons).

For a new type whose set is open, put the same refusal in the check of the rule text. Its error text gives the reason to the person who writes the rule. Other limits of an "accept" rule do not depend on the type: the mark "may send data out", the tool review and the daily budget.

## 4. Update the docs and the French catalog

Update each page that describes the comparisons:

- [Rules](../reference/rules.md) (`doc/reference/rules.md`):
  - "The comparisons": the row of the type, with its fields and whether it can have the effect "accept", with the reason.
  - The form of the value that it reads, and what is a rule failure (for the example, "The reading of a number").
  - "What the rule admin refuses": its constraints.
- [Rules on one argument](../explanation/security-model.md#rules-on-one-argument) (`doc/explanation/security-model.md`): the limits of the type and the cases that an attacker can use against it. For the example, a JSON number with a point or an exponent is read as the nearest float.
- The sentence on what a rule covers in [How it works, Rules and requester rights](../explanation/how-it-works.md#rules-and-requester-rights).
- [The fields of the waiting text](write-and-activate-rules.md#the-fields-of-the-waiting-text) (`doc/how-to/write-and-activate-rules.md`): a row for each new field.
- [The labels in French](write-and-activate-rules.md#the-labels-in-french) of the same page: the label of the comparison and of each new field.
- Each other page that lists the comparisons or the fields: search `doc/` for the name of the last comparison added.

Then update the French catalog in `src/reststroke/locale/fr/LC_MESSAGES/`, as the header of `scripts/translations.sh` says. Each new marked text needs its French text: the comparison, the `verbose_name` and the `help_text` of each field, and each error of the check.

1. Write the marked texts into `django.po`:

   ```sh
   scripts/toolchain.sh scripts/translations.sh update
   ```

2. In `django.po`, write the `msgstr` of each new text and remove its `fuzzy` flag.
3. Compile `django.mo` again, then check the catalog before the commit:

   ```sh
   scripts/toolchain.sh scripts/translations.sh update
   scripts/toolchain.sh scripts/translations.sh check
   ```

4. Commit `django.mo` with `django.po`: `django.mo` is in git.
