/**
 * live_poll.js – Vanilla JS short polling (every 5 seconds).
 *
 * Design decisions (viva-ready):
 * - Polls GET /api/shifts/live/ every 5000 ms without any frontend framework.
 * - Updates filled/capacity and vacancy cells in place using data-shift-* hooks.
 * - Displays "Last updated hh:mm:ss" from the server response.
 * - Tracks consecutive failures: after 2 failed polls, shows #stale-banner;
 *   keeps retrying and clears the banner automatically on the next success.
 */
(function () {
  const POLL_INTERVAL_MS = 5000;
  const MAX_FAILS_BEFORE_BANNER = 2;
  let consecutiveFails = 0;

  const labelEl = document.getElementById("last-updated-label");
  const bannerEl = document.getElementById("stale-banner");

  function updateDom(data) {
    if (labelEl && data.server_time_hms) {
      labelEl.textContent = "Last updated " + data.server_time_hms;
    }
    if (!Array.isArray(data.shifts)) return;

    data.shifts.forEach(function (shift) {
      const filledEl = document.querySelector(
        '[data-shift-filled="' + shift.id + '"]'
      );
      if (filledEl) {
        filledEl.textContent = shift.filled + " / " + shift.capacity;
      }

      const vacEl = document.querySelector(
        '[data-shift-vacancies="' + shift.id + '"]'
      );
      if (vacEl) {
        // Coordinator page shows plain number; volunteer list shows a badge
        if (vacEl.querySelector(".badge")) {
          vacEl.innerHTML =
            shift.vacancies > 0
              ? '<span class="badge badge-success">' + shift.vacancies + " left</span>"
              : '<span class="badge badge-danger">Full</span>';
        } else {
          vacEl.textContent = shift.vacancies;
        }
      }
    });
  }

  function markSuccess() {
    consecutiveFails = 0;
    if (bannerEl) {
      bannerEl.classList.add("hidden");
    }
  }

  function markFailure() {
    consecutiveFails += 1;
    if (bannerEl && consecutiveFails >= MAX_FAILS_BEFORE_BANNER) {
      bannerEl.classList.remove("hidden");
    }
  }

  async function poll() {
    try {
      const resp = await fetch("/api/shifts/live/", {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!resp.ok) {
        throw new Error("HTTP " + resp.status);
      }
      const data = await resp.json();
      updateDom(data);
      markSuccess();
    } catch (err) {
      markFailure();
    }
  }

  // Initial poll immediately on load, then every 5 seconds
  poll();
  setInterval(poll, POLL_INTERVAL_MS);
})();
