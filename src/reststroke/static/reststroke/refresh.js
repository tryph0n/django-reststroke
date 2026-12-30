/*
 * Keeps an open decision page up to date. The reasons are in ADR-008 (doc/adr/).
 *
 * The page works without this file: it then shows a change only when it is loaded again.
 *
 * It knows no page: each element says what the script does with it. "fact" is an outcome
 * that the person can still choose ("accepted", "refused"), or a key of the answer that
 * is not empty ("closed", "content_changed", "notice", "label", "short").
 * - data-reststroke-refresh="URL": the live region, with the state URL to ask.
 * - data-reststroke-text="key": shows this text of the answer, or its own when it is "".
 * - data-reststroke-show="fact", data-reststroke-hide="fact": is there only with the
 *   fact, or only without it.
 * - data-reststroke-outcome="outcome": a button that is off when the outcome is not
 *   possible any more.
 * - data-reststroke-status="status": the element with the class of the status.
 *
 * To keep when you change it:
 * - It sets text and never markup, a style or code from a string, because a host can
 *   run a strict Content-Security-Policy.
 * - It moves no decision button: the notice comes after the buttons, and what it hides
 *   above them keeps its room in the sheet.
 * - It never moves the focus: the person may be typing.
 * - It only turns on what the answer allows, and it does not touch the class that holds
 *   the buttons for two seconds: a new state never ends that wait early.
 * - It never sets the fingerprint of a form: a person decides on what they read.
 * - It holds no text and no rule: the server gives both (reststroke/pages/refresh.py).
 */
"use strict";

(() => {
  const PERIOD_MS = 2000;
  const TIMEOUT_MS = 10000;

  const region = document.querySelector("[data-reststroke-refresh]");
  const badge = document.querySelector("[data-reststroke-status]");
  const buttons = document.querySelectorAll("[data-reststroke-outcome]");
  const conditional = document.querySelectorAll(
    "[data-reststroke-show], [data-reststroke-hide]",
  );
  const texts = new Map();
  for (const element of document.querySelectorAll("[data-reststroke-text]")) {
    texts.set(element, element.textContent);
  }

  let timer = null;
  let asking = false;
  let final = false;

  function show(state) {
    const holds = (fact) => state.decisions.includes(fact) || Boolean(state[fact]);
    if (badge !== null) {
      badge.classList.replace(
        `reststroke-status-${badge.dataset.reststrokeStatus}`,
        `reststroke-status-${state.status}`,
      );
      badge.dataset.reststrokeStatus = state.status;
    }
    for (const button of buttons) {
      button.disabled = !holds(button.dataset.reststrokeOutcome);
    }
    for (const element of conditional) {
      const { reststrokeShow, reststrokeHide } = element.dataset;
      element.hidden = reststrokeShow ? !holds(reststrokeShow) : holds(reststrokeHide);
    }
    for (const [element, own] of texts) {
      const text = state[element.dataset.reststrokeText] || own;
      // Written only on a change: a screen reader says the region again on each write.
      if (element.textContent !== text) {
        element.textContent = text;
      }
    }
  }

  // Returns the state, or null when no state came. The second value tells whether to
  // ask again: after a server error, yes; after a redirect to the login page (status 0
  // here), a lost right or a call that is gone, no.
  async function ask() {
    try {
      const response = await fetch(region.dataset.reststrokeRefresh, {
        redirect: "manual",
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (response.ok) {
        return [await response.json(), true];
      }
      return [null, response.status >= 500];
    } catch {
      return [null, true];
    }
  }

  async function refresh() {
    clearTimeout(timer);
    if (asking || final || document.hidden) {
      return;
    }
    asking = true;
    const [state, again] = await ask();
    asking = false;
    if (state !== null) {
      show(state);
      final = state.final;
    }
    if (again) {
      timer = setTimeout(refresh, PERIOD_MS);
    }
  }

  // A hidden page asks nothing. When it shows again, it asks at once, also after an
  // answer that stopped it: the person may have signed in again in another tab.
  document.addEventListener("visibilitychange", refresh);
  timer = setTimeout(refresh, PERIOD_MS);
})();
