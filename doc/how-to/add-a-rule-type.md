# Add a rule type

This guide is for a developer of reststroke. It adds a comparison to the rules, that is a new way for a rule to compare one argument of a call. Five comparisons exist: "is exactly the value", "ends with one of the texts", "is at most the upper bound", "is at least the lower bound" and "is between the two bounds". The example is the order comparison with bounds (#587), the last one added. A host that only writes rules does not need this page: see [step 7 of "Add a tool"](add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person).

A comparison is a value of {py:class}`reststroke.models.RuleText.Comparison`. `RuleText` is the one declaration of the text of a rule. The text in force (`RuleVersion`), the waiting text (`WaitingRuleText`) and the activation all take their fields from it, so a field that you add there reaches each of them.

## 1. The rules that each type keeps

Each type keeps these rules, and each has its reason.

- **An absent argument gives "no match", except on an "ask" rule with a sensitivity level above 0, where it matches so that the call waits. A value that the type cannot read gives a rule failure.** A missing setting must block a call that has a level (it fails closed): `_result` makes this exception, so evaluation, observation and `call_requirements()` agree. When the check of a rule fails, the call goes to a person and never passes alone. A guess on an unreadable value could let a rule accept a call that it should not. `_result` gives these two answers, so a new type returns "failure", not "no match", for a value that it cannot read.
- **Each new field goes into `RuleText`.** The activation compares the fields of `RuleText.text_field_names()` between what the second person saw and the waiting text. A field kept elsewhere can change after the second person checked it.
- **A rule reads only the top-level arguments** of the call, never a nested one.
- **Each field belongs to one comparison, and the check of the rule text refuses a field that the comparison does not use.** This holds on the other comparisons too: a bound on an "exact" or an "ends with" rule is refused. A field with no effect misleads the second person who reads the text at the activation. The check of "exact" returns early, so a check of your fields placed after that return misses the "exact" rules: `_comparison_errors` runs `_bound_errors` before it for this reason.
- **The form that the type reads is strict, because a tool may read the same text in another way.** The example reads a text as a number only if it has an optional `-`, ASCII digits with no leading zero and an optional `.` with ASCII digits (`_NUMBER_TEXT` in `rules/evaluation.py`). `Decimal()` alone also reads `" 12 "`, `"1_000"`, `"+5"`, `"5e1"`, `"NaN"` and the digits of other scripts, so it does not decide the form. A leading zero is refused because a tool that reads `"010"` as octal gets 8, so a rule "accept between 9 and 10" would accept a call that the tool runs with 8. A float is read through `Decimal(repr(value))`, because `0.1 > Decimal("0.1")` is true (a float is compared by its exact binary value), and a rule must give the same result for `0.1` and `"0.1"`. Use `re.fullmatch`: `re.match` with `$` also accepts a final newline.

## 2. The places to change

1. **Declare the comparison and its fields**, in `models/rules.py`: a value of `RuleText.Comparison` with a text marked `pgettext_lazy("rule", ...)`, and the new fields of `RuleText`, each with a `help_text` that says which comparisons use it. The example adds `AT_MOST`, `AT_LEAST`, `BETWEEN`, the group `NUMBER_COMPARISONS`, and the two `DecimalField`s `lower_bound` and `upper_bound`.
2. **Add the migration.** `RuleText` is abstract, so each new field is added to `WaitingRuleText` and to `RuleVersion` (`migrations/0003_rule_bounds.py` does so). A new field is empty by default, so that an existing rule keeps its text. Run `uv run --locked ruff format` once on a new migration.
3. **Check the rule text**, in `RuleText._comparison_errors` (`models/rules.py`): refuse what the type needs and what it does not use. For the example, `_number_errors` asks for an argument name and the bounds that the comparison uses (and a lower bound not above the upper one), and refuses a value, texts and "does not match"; `_bound_errors` refuses a bound that the comparison does not use. The admin form runs `WaitingRuleText.clean()`, so no other check is needed.
4. **Evaluate the comparison**, in `rules/evaluation.py`: `_result` returns "match", "no match" or "failure" for a rule and the arguments of a call, and `_matches` holds the comparison of a text. The example reads the argument with `_number`, gives "failure" when it is not a number, and `_in_bounds` decides. `evaluate_rules`, `observed_rules` and `call_requirements` all call `_result`, so an active rule, a rule in observation and the sensitivity level of a call read the same answer.
5. **Look at the admin pages.** The admin builds its form fields and the activation page from `RuleText.text_field_names()`, so a new field appears there with no change. Look at what the page writes for the type of your field: a `DecimalField` was written with the decimal comma of the language on a French page, and the form could not read it back, so `_plain` in `admin/rules.py` writes a number as plain digits. Another type of field may need the same care.
6. **Add the tests**, at the lowest level that fails for a bug. The example has `tests/test_rule_bounds.py` (the check of the text and the result for each value, through `evaluate_rules`) and `tests/test_rule_bounds_admin.py` (the bounds go through the form, the pages and the activation, and a bound that is not a number shows its own error). `tests/rules.py` lists the fields of the text in `TEXT_FIELDS`: add the new fields there.

## 3. Decide if the type may have the effect "accept"

An "accept" rule lets a call pass with no person. A type may have the effect "accept" only if a match proves that the argument is one that the person who read the rule means to accept. Ask: does the rule cover only values that its text shows? If it also covers values far from what the text shows, the check of the rule text refuses the effect "accept".

Two cases exist:

- **"Ends with" never accepts.** The texts that end with `@company.example` also include `x@outside.example, y@company.example`, and each text that a tool reads in another way than reststroke does. `_comparison_errors` refuses the effect "accept" on this comparison. A rule "refuse" is safe: a call that it misses goes on to the other rules and, on a tool marked "sends data out", waits for a person.
- **"Between" can accept; "at most" and "at least" cannot.** A bound on one side also covers the values far on the other side: "at most 10" covers `-1000`. Two bounds close the set, so `_number_errors` allows the effect "accept" only with "between".

For a new type, put the same refusal in the check of the rule text when its set is open, with an error text that gives the reason to the person who writes the rule. Other limits of an "accept" rule do not depend on the type: no "accept" rule passes a call to a tool marked "sends data out" or to a tool to review, and the daily budget applies.

## 4. Update the docs and the French catalog

- [Rules on one argument](../explanation/security-model.md) (`doc/explanation/security-model.md`): the form of the value that the type reads, what is a rule failure, the limits (for the example, a JSON number with a point or an exponent is read as the nearest float), and whether the type can have the effect "accept", with the reason.
- The paragraph on the rules in [How it works](../explanation/how-it-works.md): the list of what a rule covers.
- [Step 7 of "Add a tool"](add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person): the list of the comparisons and of the fields of the waiting text.
- Each other page that lists the comparisons or the fields: search `doc/` for the name of the last comparison added.
- The French catalog in `src/reststroke/locale/fr/LC_MESSAGES/`: each new marked text (the comparison, the `verbose_name` and the `help_text` of each field, each error of the check) needs its French text. Follow the header of `scripts/translations.sh`: run `scripts/toolchain.sh scripts/translations.sh update`, write each new `msgstr` in `django.po`, remove its `fuzzy` flag, run `update` again, and run `scripts/toolchain.sh scripts/translations.sh check` before the commit. `django.mo` is in git: commit it with `django.po`.
