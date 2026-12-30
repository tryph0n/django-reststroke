/*
 * Keeps an open decision page up to date. The reasons are in ADR-008 (doc/adr/).
 *
 * The page works without this file: it then shows a change only when it is loaded again.
 *
 * To keep when you change it:
 * - It sets text and never markup, a style or code from a string, because a host can
 *   run a strict Content-Security-Policy.
 * - It moves no decision button: the notice comes after the buttons, and the status
 *   shows in the line of the deadline, above them.
 * - The button "Show the call as it is now" belongs to the refusal form, so that the
 *   page comes back with the typed reason. It decides nothing.
 * - It never sets the fingerprint of a form: a person decides on what they read.
 * - It holds no text and no rule: the server gives both (reststroke/pages/refresh.py).
 */
"use strict";

(() => {
  const PERIOD_MS = 2000;
  const TIMEOUT_MS = 10000;

  const region = document.querySelector("[data-reststroke-refresh]");
  const banner = region.querySelector(".reststroke-banner");
  const notice = region.querySelector(".reststroke-notice");
  const badge = document.querySelector("[data-reststroke-status]");
  const buttons = document.querySelectorAll("[data-reststroke-outcome]");
  const reload = region.querySelector("[data-reststroke-reload]");

  let timer = null;
  let asking = false;
  let final = false;

  function show(state) {
    if (badge.dataset.reststrokeStatus !== state.status) {
      badge.classList.replace(
        `reststroke-status-${badge.dataset.reststrokeStatus}`,
        `reststroke-status-${state.status}`,
      );
      badge.dataset.reststrokeStatus = state.status;
    }
    // The label can change with the status unchanged: a content that changed.
    if (badge.textContent !== state.label) {
      badge.textContent = state.label;
      badge.hidden = false;
    }
    if (reload !== null) {
      reload.hidden = !state.content_changed;
    }
    for (const button of buttons) {
      button.disabled = !state.decisions.includes(button.dataset.reststrokeOutcome);
    }
    // Written only on a change: a screen reader says the region again on each write.
    if (notice.textContent !== state.notice) {
      notice.textContent = state.notice;
      banner.hidden = state.notice === "";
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
