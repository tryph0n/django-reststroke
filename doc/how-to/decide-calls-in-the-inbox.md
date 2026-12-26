# Decide calls in the inbox

For a {term}`person who decides`: read a call, compare what the {term}`requester` asked with what the agent sends, then accept or refuse it. This page gives the steps, what a mark or a status means, and what to do in each case. [The labels in French](#the-labels-in-french) are at the end of the page. To judge a call or to word a refusal, open the link "Help" of the inbox.

## Before you start

- A right to decide the calls to the tool. Who may decide which call is in [Give the rights](add-a-tool.md#6-give-the-rights).
- If a page that this guide names does not show for you, you lack its right.

## 1. Open the list of the calls to decide

Sign in and open the {term}`inbox` at the prefix that your host chose (for example `/inbox/`; see [Install in your project](../getting-started/install.md), step 3).

The tab "Calls to decide" shows the number of calls that wait for you, for example "Calls to decide (3)". A person who may decide no tool does not see it, and is sent to "Calls in my name".

The list groups the calls by {term}`kind of work`, with "No kind" first, and the oldest call first in each group. A row can carry two marks, each its own, in this order:

- "Marked "sends data out"": the tool has that mark.
- "Above the rights of the requester": the requester has no right to make this call ({term}`above the rights`). Who may decide it is in [Give the rights](add-a-tool.md#6-give-the-rights).

A call can need several approvals, because its tool or a rule asks for them ({term}`approvals needed`): it waits for each acceptance. When you accepted such a call and it still waits for others, it leaves your list. You cannot accept it again, and your page of the call stays open for the refusal ([When you cannot accept](#when-you-cannot-accept)).

The list shows the calls as they were when the page loaded.

## 2. Read the call

Open a call with its number. The {term}`decision page` shows the exact arguments of the call, the reason why it waits, the requester and the agent. A hidden character shows in a visible form. The agent wrote much of the page, and no text that it wrote is verified. The title gives the tool and the {term}`status <status of a call>`, and the line under it says if the requester is "named by the agent" or "proven by a sign-in".

- **Alerts** at the top, when they apply:
  - "Marked "sends data out"": the tool may send data outside your organization. A new tool has the mark by default, so it can show for a tool that only reads.
  - "Above the rights of the requester".
  - "Outside the tool list of the agent".
  - "Content emptied": an empty text or no argument does not mean that the agent sent none.
- **The comparison** of the request and the call. On the left, the message of the requester, sent by the agent and "Not verified". On the right, the arguments, which are what the agent will send. Compare the two: the message is what the requester asked. The texts "what to check", tagged "Written by an administrator", come first when they are written, and say how to read the comparison.
- **The text of the agent**, the {term}`justification` and the {term}`evidence`, tagged "Written by the agent · not verified". The agent claims them; they can be false or empty.
- **The calls before this one** in the same {term}`session`. The status of a forwarded call also says what the tool did ([step 4](#4-after-the-decision)).

The arguments are the exact call that goes out: a decision carries the {term}`fingerprint` of what the page showed ([The exact call, at most once](../explanation/how-it-works.md#the-exact-call-at-most-once)). Who may decide, by {term}`sensitivity level` and group, is in [The level of a right to decide](add-a-tool.md#the-level-of-a-right-to-decide).

## 3. Accept or refuse

:::{warning}
The reason of a refusal goes to the agent as you write it. Through the agent, it can reach the requester and the provider of the model of the agent. Write nothing in it that you want to keep from them.
:::

The box "Your decision" is on the right of the page. While the call waits, it shows the {term}`deadline`. A call that is not accepted by its deadline expires and does not go to its tool, also when it has only a part of its approvals.

To accept, press "Accept this call". The call goes as it is, with the arguments of the comparison. When the call needs more approvals, it waits for the others. Once the call is accepted, you cannot withdraw your acceptance. Until its forward, a stop of the agent or a check of the forward can still refuse it. The gate sends an accepted call to its tool when the agent {term}`comes back <come back>` for the answer ([Gate interface](../reference/gate-interface.md#the-forward)).

To refuse, write a reason in the field "Reason (sent back to the agent with the refusal)" and press "Refuse this call". A refusal with an empty reason, or only white space, is not sent.

### When the call changes while you read it

When the status in the title says "Pending · content changed", press "Show the call as it is now", read the new content, then decide. The button decides nothing.

The page then comes back with the new content and the reason that you typed. A content that differs from the one at the arrival is a case of [When you cannot accept](#when-you-cannot-accept), so the page offers only the refusal.

A refusal that you send just after the content changed gets the same page, with the message that the call changed.

When another person decides the call, or it expires, the status in the title changes, and a notice under the buttons says so: "This call does not wait for a decision any more." It adds the status and, for a decision, who decided and when. The notice also tells a deadline that passes, a new approval and a content that changed. A decision that is no longer possible turns grey, and the reason that you typed stays. The rest is in [Advice to the host](host-advice.md#the-refresh-of-the-open-decision-pages).

### When you cannot accept

In the first three cases below, the page gives the reason in place of the accept button, and only the refusal stays:

| Case | What you can do |
| --- | --- |
| The call changed since it arrived: its fingerprint no longer matches | Read the call again, then refuse it |
| The deadline has passed | Refuse it |
| You already accepted it, and it waits for other persons | Refuse it if you change your mind. The admin page of the call also shows only the refusal link |
| The call no longer waits: another person decided it, or it expired | Read how it ended ([step 4](#4-after-the-decision)). The page has no form |
| The decision came without its fingerprint | Open the call again, then decide |
| You may not decide the call | The page answers as one that does not exist (404), so it does not show that the call exists. Ask for the right ([Give the rights](add-a-tool.md#6-give-the-rights)) |

## 4. After the decision

When you open a call that no longer waits, the box shows its status. A call that a rule or a person closed also shows the stamp "Accepted" or "Refused", who decided and when. For a refusal, the box "Reason sent back to the agent" shows the reason.

An expired call shows only its status. A call refused at the arrival or before the forward shows its status and the reason, with no stamp and no person. A refusal by a rule shows the label of its {term}`reason code`, not a text that a person wrote.

The decision and the {term}`outcome` are two facts. For an accepted call that was {term}`forwarded <forward>`, the box also shows "Outcome of the call: ...", which says what the tool did. The stamp "Accepted" stays in each case, because the call was accepted:

| Outcome | Meaning | What to do |
| --- | --- | --- |
| "Succeeded" | The tool answered with no error. Only this case has the green of the status "Forwarded" | Nothing. The outcome does not say that the work is right: reststroke keeps no result of the tool |
| "Failed" | The tool answered with an error | Look for the error in the tool |
| {term}`"Unknown (the call may have run or not)" <outcome "unknown">` | No outcome came within the delay | Check in the tool before you accept a call that repeats this one: the page says so too |
| "Not reported yet" | No outcome is stored, and any of the three can still come | Load the page again to see a later outcome |

A call that is not forwarded shows no outcome. When the call is forwarded while its page is open, the page writes the outcome stored then, usually "Not reported yet", and does not ask again.

## 5. Do not ask me again

When you accept a call of your own, the accept form can offer the box "Do not ask me again for this tool". Ticked, your accept also makes a {term}`personal rule` that accepts your later calls to this tool. The box shows only in the cases that [The personal rule](../reference/rules.md#the-personal-rule) lists, and is never ticked in advance.

The rule acts only after a second person activates it ({term}`two-person activation`): until then, your calls wait. When your personal rule on this tool already waits or is in force, the box changes nothing.

:::{warning}
Tick the box only if you will accept every later call to the tool unread: once active, the rule accepts them with no person.
:::

The tab "My rules" lists your personal rules with their state today. A rule shows "Waits for activation" until a second person activates it, then "Active" while it decides your calls. The other states are in [The states of a rule](write-and-activate-rules.md#check-that-it-works).

Each rule has a button "Remove the rule", for a rule that waits or is in force. After the removal, your later calls to the tool go by its other rules, and wait for a person when no rule decides them. The other rules are in [Write and activate rules](write-and-activate-rules.md).

## 6. Go on with the next call

Under the box, "Next call" links the oldest other call that you may decide. "Back to the calls to decide" goes back to the list.

## 7. Stop an agent

If you think that an agent is misused, you can {term}`stop it <stop an agent>`. The box shows "Stop the agent" only when the agent is active and you may stop agents. Who may stop them is in [Run the gate and add an agent, step 8](gate-and-agent.md#8-disable-an-agent).

1. In the box, under "Stop the agent", follow the link "Stop the agent ...".
2. Read the page that asks to confirm. To leave it without a change, follow "Back to the call".
3. Press "Stop the agent". You come back to the call with the message that the agent is stopped and its open calls are refused.

The agent stops at once. All its open calls are refused for good, also the calls that you cannot see. The inbox has no restart: an administrator enables the agent again.

## 8. The other tabs

- "Decided": the calls that you decided, with their status and outcome. A person who may decide no tool does not see the tab. A call that you may no longer decide (you lost the right, or a rule raised its level above it) still shows here, but its link answers as if the call did not exist.
- "History": the calls to each tool that you decide, and the {term}`rules in observation <rule in observation>` of the tools whose rules you write ([Give the rights](add-a-tool.md#6-give-the-rights)). A proposal decides no call: you can write it as a rule ([Write a rule from a proposal](write-and-activate-rules.md#2-optional-write-a-rule-from-a-proposal)).
- "Calls in my name": the calls that name you as the requester. If you did not ask for one, tell the contact group of its agent, or an administrator if it has none. You cannot cancel a call here: a person who may decide it can refuse it.
- "Notifications": the events that send you a message ([Tell the persons who decide](tell-the-persons-who-decide.md#3-keep-the-persons-who-want-the-event)).
- "Decision counts": shows only when your host turns it on ([Settings](../reference/settings.md#reststroke_decision_counts)) and you may read the counts of a team.

## What you can ask

- What the agent sees after your decision: [What the agent gets](../reference/gate-interface.md#what-the-agent-gets).
- What a label that you read in a refusal means: [Reason codes](../reference/reason-codes.md).

## The labels in French

The inbox shows these labels in French when the language of the person is French ([how to get the screens in French](../getting-started/install.md#the-screens-in-french)):

| English | French |
| --- | --- |
| Calls to decide | Appels à décider |
| Calls in my name | Appels à mon nom |
| Help | Aide |
| No kind | Sans type de travail |
| Above the rights of the requester | Au-delà des droits du demandeur |
| named by the agent | nommé par l’agent |
| proven by a sign-in | prouvé par une connexion |
| Marked "sends data out" | Marqué « envoie des données à l’extérieur » |
| Outside the tool list of the agent | Hors de la liste d’outils de l’agent |
| Content emptied | Contenu vidé |
| the tool | l’outil |
| Not verified | Non vérifié |
| Written by the agent · not verified | Écrit par l’agent · non vérifié |
| Written by an administrator | Écrit par un administrateur |
| Your decision | Votre décision |
| Accept this call | Accepter cet appel |
| Once the call is accepted, you cannot withdraw your acceptance. | Une fois l’appel accepté, vous ne pouvez plus retirer votre acceptation. |
| contact group ... | groupe de contact ... |
| Reason (sent back to the agent with the refusal) | Motif (renvoyé à l’agent avec le refus) |
| Refuse this call | Refuser cet appel |
| Pending · content changed | En attente · contenu modifié |
| Show the call as it is now | Afficher l’appel dans son état actuel |
| This call does not wait for a decision any more. | Cet appel n’attend plus de décision. |
| Reason sent back to the agent | Motif renvoyé à l’agent |
| Accepted | Accepté |
| Refused | Refusé |
| Outcome of the call: ... | Résultat de l’appel : ... |
| Succeeded | Réussi |
| Failed | Échoué |
| Unknown (the call may have run or not) | Inconnu (l’appel a pu s’exécuter ou non) |
| Not reported yet | Pas encore signalé |
| Forwarded | Transmis |
| Do not ask me again for this tool | Ne plus me demander pour cet outil |
| My rules | Mes règles |
| Waits for activation | Attend l’activation |
| Active | Active |
| Remove the rule | Supprimer la règle |
| Next call | Appel suivant |
| Back to the calls to decide | Retour aux appels à décider |
| Stop the agent | Arrêter l’agent |
| Stop the agent ... | Arrêter l’agent ... |
| Back to the call | Retour à l’appel |
| Decided | Décidés |
| History | Historique |
| Notifications | Notifications |
| Decision counts | Décisions par personne |
