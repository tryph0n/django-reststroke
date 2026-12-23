# Decide calls in the inbox

This page is for a person who decides: you read the calls that wait, compare what the requester asked with what the agent sends, and accept or refuse each one. The inbox pages are in English, with a French catalog; below, each name is the English text, and the French text follows in brackets the first time. Who may decide which call is not repeated here: it is in [Give the rights](add-a-tool.md#6-give-the-rights). If a page that this guide names does not show for you, you lack the right that the guide says.

## 1. Open the list of the calls to decide

Sign in and open the inbox at the prefix that your host chose (for example `/inbox/`; see [Install in your project](../getting-started/install.md), step 3). Each page has a row of tabs. The tab "Calls to decide" ("Appels à décider") shows the number of calls that wait for you, for example "Calls to decide (3)". A person who may decide no tool does not see it, and is sent to "Calls in my name" ("Appels à mon nom").

The list groups the calls by kind of work, with "No kind" first, and the oldest call first in each group. A row gives:

- `number`, a link to the call;
- `tool / Request`, the server and the tool, and under them the message of the requester after the label "Request";
- `agent`, `requester` and `arrived at`;
- `deadline`, with the time left;
- `mark`: "Above the rights of the requester" ("Au-delà des droits du demandeur") when the requester has no right to make this call; who may decide it is in [Give the rights](add-a-tool.md#6-give-the-rights).

A call can need several approvals, because its tool or a rule asks for them: it waits for each acceptance. When you accepted such a call and it still waits for others, it leaves your list: you cannot accept it again, and your page of the call stays open for the refusal (see step 3).

The list shows the calls as they were when the page loaded. A call that another person decides, or that expires, says so when you open it.

## 2. Read the call

Open a call with its number. The title gives the tool and the status, and the line under it gives the agent, the requester, whether the requester is "named by the agent" ("nommé par l’agent") or "proven by a sign-in" ("prouvé par une connexion"), and the time of arrival. The page has the sections below, in this order. Read them all before you decide: the agent wrote much of the page, and no text that it wrote is verified.

1. Alerts at the top, when they apply: "Marked "sends data out"", a call above the rights of its requester, and "Outside the tool list of the agent".
2. "Approvals" ("Approbations"), only for a call that waits and needs more than one (the admin page of the call says the same): "Approvals: 1 of 2" ("Approbations : 1 sur 2") says how many persons accepted the call and how many it needs, "Number set by: ..." ("Nombre fixé par : ...") says what asks for this number, "the tool" ("l’outil") or a rule with its version ("rule 4, version 2"), and "Accepted by: ..." ("Accepté par : ...") names them, with "(you)" after your own name.
3. "Why the call waits" ("Pourquoi l’appel attend"), when it applies: the rule that asked a person, or that would have accepted but could not, or the fact that no rule decides. A link "Open rule ..." opens the rule when you may read it.
4. "Compare the request and the call" ("Comparez la demande et l’appel"): on the left, "Message of the requester, sent by the agent", tagged "Not verified"; on the right, "Call of the agent" with the arguments, tagged "What goes out if you accept" when it applies. Compare the two: the message is what the requester asked, and the arguments are what the agent will send. The folded block "Arguments as indented JSON" shows the same arguments as JSON.
5. "Earlier calls in this session": the calls that the same agent sent under the same session reference, with `time`, `tool`, `status` and `decided by`. The status of a forwarded call also says what the tool did, as step 3 explains. A call that you may not see shows as "A call that you may not see."
6. "Text of the agent": the `justification` and the `evidence`, tagged "Written by the agent · not verified" ("Écrit par l’agent · non vérifié"). The agent claims them; they can be false or empty.
7. "The agent and who may decide": the purpose of the agent, its contact group, the two texts "what to check" for the tool and for the kind of work, the tool list of the agent, the sensitivity level of the call ("sensitivity level", with the rule and version that gave it when it is above 0), and the groups that may decide. Only the groups whose right covers that level are named: when none does, the page says that only a superuser may decide. The texts tagged "Written by an administrator" come from your administrators.
8. "Details of the call": the number, the agent, the session, the origin reference, the kind, and the other fields of the call.
9. "Earlier refusals of this tool in this session", when there are some, with the reason of each. The reasons that are codes show as their label: see [Reason codes](../reference/reason-codes.md).

The arguments are the exact call that goes out. reststroke keeps a fingerprint of what the page showed ([The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once)); a decision carries it.

## 3. Accept or refuse

The box "Your decision" ("Votre décision") is on the right of the page. While the call waits, it shows the deadline: "deadline passed" ("date limite passée"), or the time that is left ("reste 5 heures"), and the date.

While you read a call that waits, the page asks for its state every 2 s, so you do not need to load it again. The page stops asking, and does not say so, when your session ends, when you may no longer decide the call, or when the site limits the number of requests. It then asks once more each time you come back to its tab. When another person decides the call, or it expires, the status in the title changes, and a notice under the buttons says "This call does not wait for a decision any more." ("Cet appel n’attend plus de décision."), with the status and, for a decision, who decided and when. The notice also tells a deadline that passes, a new approval, and a content that changed. When the content changed, the status in the title says it too: "Pending · content changed" ("En attente · contenu modifié"). A decision that is no longer possible turns grey. The buttons do not move, and the reason that you typed stays. When the content changed, the button "Show the call as it is now" ("Afficher l’appel dans son état actuel") appears under the buttons. It loads the page with the new content and the reason that you typed, and decides nothing: read the new content, then press "Refuse this call" ("Refuser cet appel") again. A refusal that you send just after the content changed gets the same page, with the message that the call changed. The time that is left stays as it was when the page loaded. The admin pages that accept and refuse a call do the same. On the page that refuses, the button keeps the reason too; on the page that accepts, "Show the call as it is now" is a link to the page of the call, which has no reason field. The page that refuses says nothing when only the deadline passes, because the refusal is still possible. If your session ended, the reason is lost at the sign-in.

To accept, press "Accept this call" ("Accepter cet appel"). The call goes as it is, with the arguments of the comparison. The page then says "The call is accepted." ("L’appel est accepté.") and the gate sends the call to its tool when the agent comes back for the answer ([Gate interface](../reference/gate-interface.md#the-forward)).

To refuse, write a reason in the field "Reason (sent back to the agent with the refusal)" ("Motif (renvoyé à l’agent avec le refus)") and press "Refuse this call" ("Refuser cet appel"). A refusal with an empty reason, or a reason of white space only, is not sent: the page says "A reason is needed to refuse a call." ("Un motif est nécessaire pour refuser un appel."). The text that you write goes to the agent as you write it, and it can reach the requester and the AI provider through the agent, so write nothing that you want to keep from them. The page then says "The call is refused." ("L’appel est refusé.").

A call that waits can show no accept button. The page then gives the reason in its place, and only the refusal stays:

- the call changed since it arrived (its fingerprint no longer matches): "This call changed since it arrived: it cannot be accepted, only refused." Read it again before you refuse it;
- the deadline has passed: "The deadline of this call has passed: it cannot be accepted, only refused."
- you already accepted a call that needs several approvals: "You already accepted this call: it waits for the acceptance of other persons." You can still refuse it. The admin page of the call shows the refusal link only, too.

A call that no longer waits (another person decided it, or it expired) shows no form: "This call does not wait for a decision any more."

A page that says "The decision came without the fingerprint of the call" asks you to open the call again, then decide. When you may not decide the call, the page answers as if the call did not exist (404), so it does not show that the call exists.

When you open a call that no longer waits (also one that you just decided), the box shows the status, and for a refusal the box "Reason sent back to the agent" ("Motif renvoyé à l’agent"). A call that a rule or a person closed also shows the stamp "Accepted" or "Refused" ("Accepté", "Refusé"), who decided and when; an accepted call that needed several approvals names each person who accepted it. An expired call, and a call refused at the arrival or before the forward, show no stamp, no person and no time: only the status and the reason. A refusal by a rule or at the arrival shows the label of its code, not a text that a person wrote.

The decision and the outcome are two facts. For an accepted call that was forwarded, the box also shows "Outcome of the call" ("Résultat de l’appel"), which says what the tool did, and the stamp "Accepted" stays in each case, because the call was accepted:

- "Succeeded" ("Réussi"): the tool answered with no error. This does not say that the work is right, because reststroke keeps no result of the tool. Only this case has the green of the status "Forwarded".
- "Failed" ("Échoué"): the tool answered with an error.
- "Unknown (the call may have run or not)" ("Inconnu (l’appel a pu s’exécuter ou non)"): no outcome came within the delay. The page adds: check in the tool before you accept a call that repeats this one.
- "Not reported yet" ("Pas encore signalé"): no outcome is stored, and any of the three can still come.

A call that waits, an accepted call that is not yet forwarded, a refused call and an expired call show no outcome. A page that stays open when the call is forwarded writes the outcome stored at that time, usually "Not reported yet", and does not ask again: load the page again to see a later outcome. The status of a call reads "Forwarded · Failed" in the other places that show it (step 2, point 5, and step 7).

## 4. Do not ask me again

When you decide a call of your own, within your rights, to a tool that is not marked "sends data out", and the call needs one approval, the accept form can offer a box "Do not ask me again for this tool" ("Ne plus me demander pour cet outil"). It is never ticked in advance. Ticked, your accept also makes a personal rule that accepts your later calls to this tool. The rule acts only after a second person activates it: until then your calls wait. After the accept, the page tells you so in a second message, which starts with "The personal rule is made." ("La règle personnelle est créée."). When you already have a personal rule on this tool with a text in force, the box changes nothing and the message says so instead: "You already have a personal rule on this tool: Active. The box changed nothing." ("Vous avez déjà une règle personnelle sur cet outil : Active. La case n’a rien changé."), with the state of that rule today, as the tab "My rules" shows it. A rule that you find waiting still gets the first message.

The tab "My rules" ("Mes règles") lists your personal rules with their state today: "Waits for activation" ("Attend l’activation") until a second person activates the rule, then "Active" ("Active") while it decides your calls. A rule in force decides no call when its end date is past ("Ended", "Terminée"), when its start date is to come ("Not yet in force", "Pas encore en vigueur") or when it is in observation ("In observation", "En observation"); the date states come before observation, and "{state}, a change waits" ("{state}, une modification attend") marks a change that waits for activation. Each rule has a button "Remove the rule" ("Supprimer la règle"). After the removal, your next calls to the tool wait for a person again. The rules of the other kinds are written in the admin, or from a proposal on the tab "History": see [Add a tool, step 7](add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person). Tick the box only if you will accept every later call to the tool unread.

## 5. Go on with the next call

Under the box, "Next call" ("Appel suivant") links the oldest other call that you may decide, with its requester and the time left. "Back to the calls to decide" ("Retour aux appels à décider") goes back to the list. The breadcrumb at the top of the page does the same.

## 6. Stop an agent

If you think that an agent is misused, the box shows "Stop the agent" ("Arrêter l’agent") with a link "Stop the agent <name>". The link shows only when the agent is active and you may stop agents ([Run the gate and add an agent, step 8](gate-and-agent.md#8-disable-an-agent)). The link opens a page that asks to confirm. When you press "Stop the agent", the agent stops at once, all its open calls are refused for good (also the calls that you cannot see), and the agent cannot send them again. You come back to the call with the message "The agent <name> is stopped. Its open calls are refused." ("L’agent <nom> est arrêté. Ses appels ouverts sont refusés."). The inbox has no restart: an administrator enables the agent again. "Back to the call" ("Retour à l’appel") leaves the page without a change.

## 7. The other tabs

- "Decided" ("Décidés"): the calls that you decided, newest first, with the status of the call and its outcome, your decision and the reason of a refusal. An accepted call that was refused before the forward shows "Refused", not a forward. A call that you may no longer decide, because you lost the right, because a rule raised its sensitivity level above your right, or because the arguments of the call were emptied and a rule with a level asks for them, still shows here; its link then answers as if the call did not exist. A person who may decide no tool does not see the tab.
- "History" ("Historique"): the history of the calls to each tool that you decide with the status and the outcome of each call, and the rules in observation of the tools whose rules you write ([Add a tool, step 6](add-a-tool.md#6-give-the-rights)). The page of a tool has the link to the observation of its rules. The number of a call above your right links to a page that answers as if the call did not exist. When you may both decide the calls to a tool and write its rules, the list also links to the page of its proposed rules ("règles proposées"): the rules that the repeated decisions of persons on that tool could support, "accept" for calls that persons accepted and "refuse" for calls that they refused. A proposal covers every call to the tool, or the calls whose one argument is exactly one text. It shows its number of calls, the newest 20 of them with the time of their decision, and, for an "accept" proposal, a warning that the rule would accept every value of the other arguments (it names those that differed) or every call to the tool. A proposal decides no call, is computed at each load and is stored nowhere; it names no requester and no person who decided. A person who also has the model permission to add a rule sees under each proposal the button "Write this rule" ("Écrire cette règle"): it writes the rule with a waiting text in observation mode, and the text waits for a second person to activate it in the admin ([Add a tool, step 7](add-a-tool.md#7-write-and-activate-the-rules-with-a-second-person)). A person with only one of the two rights, or no right on the tool, gets the page that answers as if it did not exist. A person with both rights on a tool that is not to review, whose right to decide the tool is below the highest sensitivity level of the calls that persons decided on it (a superuser is never below) sees one sentence and no proposal, because a missing proposal would tell something about a call whose arguments the person cannot see.
- "Calls in my name" ("Appels à mon nom"): the calls that name you as the requester, with their status and outcome, who decided, and the reason of a refusal. The rows have no link.
- "Notifications": the events that send you a message, and nothing else (no call, no right, no deadline). Tick "Every event, also a later one", or "Or only these events", and press "Save the choice" ("Enregistrer le choix"). A person who may set the choice of other persons sees their list under "Other persons". The events are in [Host advice](host-advice.md).
- "Decision counts" ("Décisions par personne"): shows only when your host turns the setting [`RESTSTROKE_DECISION_COUNTS`](../reference/settings.md#reststroke_decision_counts) on and you may read the counts of a team. You give a first and a last day.

## What you can ask

- What the agent sees after your decision: [What the agent gets](../reference/gate-interface.md#what-the-agent-gets).
- What a label that you read in a refusal means: [Reason codes](../reference/reason-codes.md).
- The words of this page: [Glossary](../reference/glossary.md).
