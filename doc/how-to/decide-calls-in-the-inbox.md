# Decide calls in the inbox

For a {term}`person who decides`: read a call, compare what the {term}`requester` asked with what the agent sends, then accept or refuse it. [The labels in French](#the-labels-in-french) are at the end of the page.

## Before you start

- A right to decide the calls to the tool. Who may decide which call is in [Give the rights](add-a-tool.md#6-give-the-rights).
- If a page that this guide names does not show for you, you lack the right that the guide says.

## 1. Open the list of the calls to decide

Sign in and open the {term}`inbox` at the prefix that your host chose (for example `/inbox/`; see [Install in your project](../getting-started/install.md), step 3). Each page has a row of tabs, then the link "Help", which opens a page on how to judge a call and how to word a refusal in a new tab, so a reason that you typed stays on the page. The link shows to each signed-in person, but not on the page that refuses a sign-in way.

The tab "Calls to decide" shows the number of calls that wait for you, for example "Calls to decide (3)". A person who may decide no tool does not see it, and is sent to "Calls in my name".

The list groups the calls by {term}`kind of work`, with "No kind" first, and the oldest call first in each group. A row gives:

- `number`, a link to the call;
- `tool / Request`, the server and the tool, and under them the message of the requester after the label "Request";
- `agent`, `requester` and `arrived at`;
- `deadline`, with the time left;
- `mark`: "Marked "sends data out"" when the tool has that mark, and "Above the rights of the requester" when the requester has no right to make this call ({term}`above the rights`), each as its own mark, in this order. Who may decide it is in [Give the rights](add-a-tool.md#6-give-the-rights).

A call can need several approvals, because its tool or a rule asks for them ({term}`approvals needed`): it waits for each acceptance. When you accepted such a call and it still waits for others, it leaves your list. You cannot accept it again, and your page of the call stays open for the refusal ([When you cannot accept](#when-you-cannot-accept)).

The list shows the calls as they were when the page loaded. A call that another person decides, or that expires, says so when you open it.

## 2. Read the call

Open a call with its number: the title of its {term}`decision page` gives the tool and the {term}`status <status of a call>`. The line under it names the agent and the requester, and gives the time of arrival. It also says if the requester is "named by the agent" or "proven by a sign-in".

The page has the sections below, in this order. Read them all before you decide: the agent wrote much of the page, and no text that it wrote is verified.

### The top of the page

1. Alerts at the top, when they apply:
   - "Marked "sends data out"", with the sentence "This tool may send data outside your organization. Check which data, and who receives them." (a new tool has the mark by default, so it can show for a tool that only reads);
   - "Above the rights of the requester";
   - "Outside the tool list of the agent";
   - "Content emptied": an empty text or no argument does not mean that the agent sent none.
2. "Approvals", only for a call that waits and needs more than one; the admin page of the call says the same.
   - "Approvals: 1 of 2" says how many persons accepted the call and how many it needs.
   - "Number set by: ..." says what asks for this number: "the tool", or a rule with its version ("rule 4, version 2").
   - "Accepted by: ..." names them, with "(you)" after your own name.
3. "Why the call waits", when it applies. It names the rule that asked a person, or the rule that would have accepted but could not, or says that no rule decides. A link "Open rule ..." opens the rule in the admin, when you may open it there.

### The request, the call and the session

4. "Compare the request and the call". First come the texts "what to check for the tool" and "what to check for the kind of work", tagged "Written by an administrator", when they are written: they say how to read the comparison, and a text that is not written shows nothing. Then "Both sides below come from the agent." On the left, "Message of the requester, sent by the agent", tagged "Not verified". On the right, "Call of the agent" with the arguments, tagged "What goes out if you accept" when it applies.
   - Compare the two: the message is what the requester asked, and the arguments are what the agent will send.
   - The folded block "Arguments as indented JSON" shows the same arguments as JSON.
5. "Earlier calls in this session": the calls that the same agent sent under the same {term}`session` reference, with `time`, `tool`, `status` and `decided by`. The status of a forwarded call also says what the tool did, as [step 4](#4-after-the-decision) explains. A call that you may not see shows as "A call that you may not see."
6. "Text of the agent": the {term}`justification` and the {term}`evidence`, tagged "Written by the agent · not verified". The agent claims them; they can be false or empty.

The arguments are the exact call that goes out. reststroke keeps a {term}`fingerprint` of what the page showed ([The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once)); a decision carries it.

### Who may decide, and the call details

7. "The agent and who may decide":
   - the purpose of the agent and its contact group;
   - the {term}`tool list of the agent <tool list of an agent>`;
   - the {term}`sensitivity level` of the call, with the rule and the version that gave it when it is above 0;
   - the groups that may decide. Only the groups whose right covers that level are named; when none does, the page says "Only a superuser may decide."

   The purpose carries the tag "Written by an administrator": your administrators wrote it. The two texts "what to check" are in the comparison (step 4).
8. "Details of the call": the number, the agent, the session, the origin reference, the kind, and the other fields of the call.
9. "Earlier refusals of this tool in this session", when there are some, with the reason of each. The reasons that are codes show as their label: see [Reason codes](../reference/reason-codes.md).

## 3. Accept or refuse

:::{warning}
The reason of a refusal goes to the agent as you write it. Through the agent, it can reach the requester and the provider of the model of the agent. Write nothing in it that you want to keep from them.
:::

The box "Your decision" is on the right of the page. While the call waits, it shows the {term}`deadline`: "deadline passed", or the time that is left ("5 hours left"), and the date. While the call waits and its deadline has not passed, a sentence says "If the call is not accepted by then, it expires: it does not go to its tool." It says "not accepted", because a call that has only a part of its approvals at the deadline expires too.

To accept, press "Accept this call". The call goes as it is, with the arguments of the comparison. The page then says "The call is accepted. It goes to its tool when the agent comes back for the answer.", or "Your acceptance is recorded. The call waits for the acceptance of other persons." when the call needs more approvals. Once the call is accepted, you cannot withdraw your acceptance. Until its forward, a stop of the agent or a check of the forward can still refuse it.

The gate sends an accepted call to its tool when the agent {term}`comes back <come back>` for the answer ([Gate interface](../reference/gate-interface.md#the-forward)).

To refuse, write a reason in the field "Reason (sent back to the agent with the refusal)" and press "Refuse this call". The page then says "The call is refused."

A refusal with an empty reason, or only white space, is not sent. The page then says "A reason is needed to refuse a call."

### When the call changes while you read it

When the status in the title says "Pending · content changed", press "Show the call as it is now", read the new content, then decide. The button shows under the buttons of the decision, and it decides nothing.

The page then comes back with the new content and the reason that you typed. It offers the accept only when no case of [When you cannot accept](#when-you-cannot-accept) holds. A content that differs from the one at the arrival is one of these cases, so the page then offers only the refusal.

A refusal that you send just after the content changed gets the same page, with the message that the call changed. If your session ended, the reason is lost at the sign-in.

:::{dropdown} How the page follows the call
- While you read a call that waits, the page asks for its state every 2 s, so you do not need to load it again.
- The page stops asking, with no message, after an answer that refuses the question. For example: your session ended, you may no longer decide the call, or the site limits the number of requests.
- A page in a hidden tab asks nothing. It asks again each time you come back to its tab.
- When another person decides the call, or it expires, the status in the title changes. A notice under the buttons says so: "This call does not wait for a decision any more." It adds the status and, for a decision, who decided and when.
- The notice also tells a deadline that passes, a new approval, and a content that changed.
- A decision that is no longer possible turns grey. The buttons do not move, and the reason that you typed stays. The time that is left stays as it was when the page loaded.
- The admin pages that accept and refuse a call do the same. On the page that refuses, the button keeps the reason too. On the page that accepts, "Show the call as it is now" links to the page of the call, which has no reason field.
- The admin page that refuses says nothing when only the deadline passes, because the refusal is still possible.
:::

### When you cannot accept

In the first three cases below, the page gives the reason in place of the accept button, and only the refusal stays:

| Case | What the page says | What you can do |
| --- | --- | --- |
| The call changed since it arrived: its fingerprint no longer matches | "This call changed since it arrived: it cannot be accepted, only refused. Read it again before you refuse it." | Read the call again, then refuse it |
| The deadline has passed | "The deadline of this call has passed: it cannot be accepted, only refused." | Refuse it |
| You already accepted it, and it waits for other persons | "You already accepted this call: it waits for the acceptance of other persons." | Refuse it if you change your mind. The admin page of the call also shows only the refusal link |
| The call no longer waits: another person decided it, or it expired | "This call does not wait for a decision any more.", with no form | Read how it ended ([step 4](#4-after-the-decision)) |
| The decision came without its fingerprint | "The decision came without the fingerprint of the call. Open the call again, then accept it or refuse it." | Open the call again, then decide |
| You may not decide the call | The answer of a page that does not exist (404), so the page does not show that the call exists | Ask for the right ([Give the rights](add-a-tool.md#6-give-the-rights)) |

## 4. After the decision

When you open a call that no longer waits, also one that you just decided, the box shows its status. For a refusal, it also shows the box "Reason sent back to the agent".

A call that a rule or a person closed also shows the stamp "Accepted" or "Refused", who decided and when. An accepted call that needed several approvals names each person who accepted it.

An expired call shows only its status. A call refused at the arrival or before the forward shows its status and the reason, with no stamp, no person and no time. A refusal by a rule or at the arrival shows the label of its {term}`reason code`, not a text that a person wrote.

The decision and the {term}`outcome` are two facts. For an accepted call that was {term}`forwarded <forward>`, the box also shows "Outcome of the call: ...", which says what the tool did. The stamp "Accepted" stays in each case, because the call was accepted:

| Outcome | Meaning | What to do |
| --- | --- | --- |
| "Succeeded" | The tool answered with no error. Only this case has the green of the status "Forwarded" | Nothing. The outcome does not say that the work is right: reststroke keeps no result of the tool |
| "Failed" | The tool answered with an error | Look for the error in the tool |
| {term}`"Unknown (the call may have run or not)" <outcome "unknown">` | No outcome came within the delay | Check in the tool before you accept a call that repeats this one: the page says so too |
| "Not reported yet" | No outcome is stored, and any of the three can still come | Load the page again to see a later outcome |

A call that waits, an accepted call that is not yet forwarded, a refused call and an expired call show no outcome. When the call is forwarded while its page is open, the page writes the outcome stored then, usually "Not reported yet". It does not ask again.

The other places that show the status of a call read, for example, "Forwarded · Failed" ([step 2](#2-read-the-call), point 5, and [step 8](#8-the-other-tabs)).

## 5. Do not ask me again

When you accept a call of your own, the accept form can offer the box "Do not ask me again for this tool". Ticked, your accept also makes a {term}`personal rule` that accepts your later calls to this tool. The box shows only when all of these hold:

- you are the requester of the call: it is your {term}`own call`;
- the call is within your rights: it did not arrive above them;
- the tool does not reserve the decision of your own calls to a right that you lack ({py:class}`~reststroke.models.OwnCallRight`, see [Give the rights](add-a-tool.md#6-give-the-rights));
- the tool is not marked {term}`"sends data out"`;
- the call needs one approval, from its tool and from its rules;
- no "refuse" rule, no rule that fails and no "ask" rule decides this call today, because they win over "accept": your later calls like it would wait, or be refused, all the same. An "ask" rule with a condition hides the box only on the calls that it matches. A rule in observation or outside its dates decides nothing and does not count. The box stays on a call that waits only for the daily budget of an "accept" rule, for the review of its tool or for the right of its agent, because those clear.

The box is never ticked in advance. The rule acts only after a second person activates it ({term}`two-person activation`): until then, your calls wait.

After the accept, a second message says "The personal rule is made. It waits for a second person to activate it: until then your calls to this tool wait for a decision." You get it too when your personal rule on this tool already waits for its activation.

When your personal rule on this tool already has a text in force, the box changes nothing. The message then gives the state of that rule today, as the tab "My rules" shows it. For example: "You already have a personal rule on this tool: Active. The box changed nothing."

:::{warning}
Tick the box only if you will accept every later call to the tool unread: once active, the rule accepts them with no person.
:::

The tab "My rules" lists your personal rules with their state today. A rule shows "Waits for activation" until a second person activates it, then "Active" while it decides your calls. The other states are in [The states of a rule](write-and-activate-rules.md#check-that-it-works).

Each rule has a button "Remove the rule", for a rule that waits or is in force. After the removal, your later calls to the tool go by its other rules, and wait for a person when no rule decides them. The rules of the other kinds are written in the admin, or from a proposal on the tab "History": see [Write and activate rules](write-and-activate-rules.md).

## 6. Go on with the next call

Under the box, "Next call" links the oldest other call that you may decide, with its requester and the time left. "Back to the calls to decide" goes back to the list. The breadcrumb at the top of the page does the same.

## 7. Stop an agent

If you think that an agent is misused, you can {term}`stop it <stop an agent>`. The box shows "Stop the agent" only when the agent is active and you may stop agents. Who may stop them is in [Run the gate and add an agent, step 8](gate-and-agent.md#8-disable-an-agent).

1. In the box, under "Stop the agent", follow the link "Stop the agent ...".
2. Read the page that asks to confirm. To leave it without a change, follow "Back to the call".
3. Press "Stop the agent". You come back to the call with the message "The agent ... is stopped. Its open calls are refused."

The agent stops at once. All its open calls are refused for good, also the calls that you cannot see. The agent cannot send them again until it is restarted.

The inbox has no restart: an administrator enables the agent again.

## 8. The other tabs

- "Decided": the calls that you decided, newest first, with the status of the call and its outcome, your decision and the reason of a refusal.
  - An accepted call that was refused before the forward shows "Refused", not a forward.
  - A call that you may no longer decide still shows here, but its link answers as if the call did not exist. For example, you lost the right, or a rule raised its level above your right. Or its arguments were emptied, and a rule with a level asks for them.
  - A person who may decide no tool does not see the tab.
- "History": the history of the calls to each tool that you decide, with the status and the outcome of each call.
  - It also gives the {term}`rules in observation <rule in observation>` of the tools whose rules you write ([Give the rights](add-a-tool.md#6-give-the-rights)). The page of a tool has the link to the observation of its rules.
  - The number of a call above your right links to a page that answers as if the call did not exist.
  - When you may both decide the calls to a tool and write its rules, the list links to its {term}`proposed rules <proposed rule>`. A proposal decides no call: you can write it as a rule that waits for a second person ([Write a rule from a proposal](write-and-activate-rules.md#2-optional-write-a-rule-from-a-proposal)).
- "Calls in my name": the calls that name you as the requester, with their request (the message of the requester), their status and outcome, the time left of a call that waits (or "deadline passed"), who decided, and the reason of a refusal. Under the name of the agent, a row names its contact group. If you did not ask for one of these calls, tell the contact group of its agent, or an administrator if it has none. You cannot cancel a call on this page. While a call waits, a person who may decide it can refuse it. The rows have no link.
- "Notifications": the events that send you a message, and nothing else (no call, no right, no deadline).
  - Tick "Every event, also a later one", or "Or only these events", and press "Save the choice". The events of a refused call have their own group, "A refused call, by reason", with one box for each reason.
  - A person who may set the choice of other persons sees their list under "Other persons".
  - The events are in [Tell the persons who decide](tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event).
- "Decision counts": shows only when your host turns the setting [`RESTSTROKE_DECISION_COUNTS`](../reference/settings.md#reststroke_decision_counts) on and you may read the counts of a team. You give a first and a last day.

## What you can ask

- What the agent sees after your decision: [What the agent gets](../reference/gate-interface.md#what-the-agent-gets).
- What a label that you read in a refusal means: [Reason codes](../reference/reason-codes.md).
- The words of this page: [Glossary](../reference/glossary.md).

## The labels in French

The inbox shows these labels in French when the language of the person is French:

| English | French |
| --- | --- |
| Calls to decide | Appels à décider |
| Calls in my name | Appels à mon nom |
| Help | Aide |
| No kind | Sans type de travail |
| Request | Demande |
| Above the rights of the requester | Au-delà des droits du demandeur |
| named by the agent | nommé par l’agent |
| proven by a sign-in | prouvé par une connexion |
| Marked "sends data out" | Marqué « envoie des données à l’extérieur » |
| This tool may send data outside your organization. Check which data, and who receives them. | Cet outil peut envoyer des données hors de votre organisation. Vérifiez lesquelles, et qui les reçoit. |
| Outside the tool list of the agent | Hors de la liste d’outils de l’agent |
| Content emptied | Contenu vidé |
| Approvals | Approbations |
| Approvals: 1 of 2 | Approbations : 1 sur 2 |
| Number set by: ... | Nombre fixé par : ... |
| the tool | l’outil |
| rule 4, version 2 | règle 4, version 2 |
| Accepted by: ... | Accepté par : ... |
| (you) | (vous) |
| Why the call waits | Pourquoi l’appel attend |
| Open rule ... | Ouvrir la règle ... |
| Compare the request and the call | Comparez la demande et l’appel |
| Message of the requester, sent by the agent | Message du demandeur, transmis par l’agent |
| Not verified | Non vérifié |
| Call of the agent | Appel de l’agent |
| What goes out if you accept | Ce qui part si vous acceptez |
| Arguments as indented JSON | Arguments en JSON indenté |
| Earlier calls in this session | Appels précédents de cette session |
| A call that you may not see. | Un appel que vous ne pouvez pas voir. |
| Text of the agent | Texte de l’agent |
| Written by the agent · not verified | Écrit par l’agent · non vérifié |
| The agent and who may decide | L’agent et qui peut décider |
| Both sides below come from the agent. | Les deux côtés ci-dessous viennent de l’agent. |
| what to check for the tool | à vérifier pour l’outil |
| what to check for the kind of work | à vérifier pour le type de travail |
| Only a superuser may decide. | Seul un superutilisateur peut décider. |
| Written by an administrator | Écrit par un administrateur |
| Details of the call | Détails de l’appel |
| Earlier refusals of this tool in this session | Refus précédents de cet outil dans cette session |
| Your decision | Votre décision |
| deadline passed | date limite passée |
| 5 hours left | reste 5 heures |
| Accept this call | Accepter cet appel |
| Once the call is accepted, you cannot withdraw your acceptance. | Une fois l’appel accepté, vous ne pouvez plus retirer votre acceptation. |
| If the call is not accepted by then, it expires: it does not go to its tool. | Si l’appel n’est pas accepté d’ici là, il expire : il ne part pas vers son outil. |
| contact group ... | groupe de contact ... |
| The call is accepted. It goes to its tool when the agent comes back for the answer. | L’appel est accepté. Il part vers son outil quand l’agent revient chercher la réponse. |
| Your acceptance is recorded. The call waits for the acceptance of other persons. | Votre acceptation est enregistrée. L’appel attend l’acceptation d’autres personnes. |
| Reason (sent back to the agent with the refusal) | Motif (renvoyé à l’agent avec le refus) |
| Refuse this call | Refuser cet appel |
| The call is refused. | L’appel est refusé. |
| A reason is needed to refuse a call. | Un motif est nécessaire pour refuser un appel. |
| Pending · content changed | En attente · contenu modifié |
| Show the call as it is now | Afficher l’appel dans son état actuel |
| This call does not wait for a decision any more. | Cet appel n’attend plus de décision. |
| This call changed since it arrived: it cannot be accepted, only refused. Read it again before you refuse it. | Cet appel a changé depuis son arrivée : il ne peut pas être accepté, seulement refusé. Relisez-le avant de le refuser. |
| The deadline of this call has passed: it cannot be accepted, only refused. | La date limite de cet appel est passée : il ne peut pas être accepté, seulement refusé. |
| You already accepted this call: it waits for the acceptance of other persons. | Vous avez déjà accepté cet appel : il attend l’acceptation d’autres personnes. |
| The decision came without the fingerprint of the call. Open the call again, then accept it or refuse it. | La décision est arrivée sans l’empreinte de l’appel. Ouvrez l’appel de nouveau, puis acceptez-le ou refusez-le. |
| Reason sent back to the agent | Motif renvoyé à l’agent |
| Accepted | Accepté |
| Refused | Refusé |
| Outcome of the call: ... | Résultat de l’appel : ... |
| Succeeded | Réussi |
| Failed | Échoué |
| Unknown (the call may have run or not) | Inconnu (l’appel a pu s’exécuter ou non) |
| Check in the tool before you accept a call that repeats this one. | Vérifiez dans l’outil avant d’accepter un appel qui répète celui-ci. |
| Not reported yet | Pas encore signalé |
| Forwarded | Transmis |
| Do not ask me again for this tool | Ne plus me demander pour cet outil |
| The personal rule is made. It waits for a second person to activate it: until then your calls to this tool wait for a decision. | La règle personnelle est créée. Elle attend qu’une seconde personne l’active : d’ici là, vos appels à cet outil attendent une décision. |
| You already have a personal rule on this tool: Active. The box changed nothing. | Vous avez déjà une règle personnelle sur cet outil : Active. La case n’a rien changé. |
| My rules | Mes règles |
| Waits for activation | Attend l’activation |
| Active | Active |
| Remove the rule | Supprimer la règle |
| Next call | Appel suivant |
| Back to the calls to decide | Retour aux appels à décider |
| Stop the agent | Arrêter l’agent |
| Stop the agent ... | Arrêter l’agent ... |
| Back to the call | Retour à l’appel |
| The agent ... is stopped. Its open calls are refused. | L’agent ... est arrêté. Ses appels ouverts sont refusés. |
| Decided | Décidés |
| History | Historique |
| Notifications | Notifications |
| Every event, also a later one | Chaque événement, aussi un événement futur |
| Or only these events | Ou seulement ces événements |
| A refused call, by reason | Un appel refusé, selon le motif |
| Save the choice | Enregistrer le choix |
| Other persons | Autres personnes |
| Decision counts | Décisions par personne |
| Inbox (name of the tabs) | Boîte de réception |
| Breadcrumb (name of the path to the page) | Fil d’Ariane |
| Pages (name of the page numbers) | Pages |
