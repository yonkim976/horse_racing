/* Shared desktop venue background: stretch, blend colors, and settle. */
(() => {
  "use strict";
  if (document.documentElement.dataset.layout !== "desktop") return;

  window.MapilogVenueSlider = function () {
    let venueSlider = null;

    function destroy() {
      if (!venueSlider) return;
      cancelAnimationFrame(venueSlider.frame);
      venueSlider.observer?.disconnect();
      venueSlider.indicator.remove();
      venueSlider.bar.removeAttribute("data-venue-slider");
      venueSlider.bar.removeAttribute("data-venue-moving");
      venueSlider.bar.querySelectorAll("[data-venue-target]").forEach((link) =>
        link.removeAttribute("data-venue-target"));
      venueSlider = null;
    }

    function venuePose(button) {
      const bar = button.closest(".schedule-venue-filter");
      const bounds = bar.getBoundingClientRect();
      const rect = button.getBoundingClientRect();
      const rgb = getComputedStyle(button).getPropertyValue("--venue-rgb").trim().split(/\s+/).map(Number);
      return {
        x: rect.left - bounds.left - bar.clientLeft,
        y: rect.top - bounds.top - bar.clientTop,
        width: rect.width, height: rect.height,
        color: rgb.length === 3 && rgb.every((v) => Number.isFinite(v) && v >= 0 && v <= 255) ? rgb : [16, 185, 129],
      };
    }

    function paintVenue(slider, pose) {
      slider.pose = pose;
      const rgb = pose.color.map(Math.round).join(",");
      slider.indicator.style.setProperty("--venue-color", `rgb(${rgb})`);
      Object.assign(slider.indicator.style, {
        left: pose.x + "px", top: pose.y + "px",
        width: pose.width + "px", height: pose.height + "px",
        backgroundColor: `rgba(${rgb},var(--venue-fill-alpha,.18))`,
        borderColor: `rgba(${rgb},var(--venue-border-alpha,.65))`,
      });
    }

    function moveVenue(button, animated = true) {
      const slider = venueSlider;
      if (!slider || !button || button.closest(".schedule-venue-filter") !== slider.bar) return;
      const goal = venuePose(button);
      const start = slider.pose || goal;
      cancelAnimationFrame(slider.frame);
      slider.target = button.dataset.meet;
      slider.indicator.hidden = false;
      slider.bar.querySelectorAll("a[data-meet]").forEach((link) =>
        link.toggleAttribute("data-venue-target", link === button));
      const distance = Math.abs(goal.x - start.x) + Math.abs(goal.width - start.width);
      if (!animated || distance < .5 || matchMedia("(prefers-reduced-motion: reduce)").matches) {
        paintVenue(slider, goal);
        slider.bar.removeAttribute("data-venue-moving");
        return;
      }
      // Extend the leading edge first, then let the trailing edge catch up.
      // Only the colored background deforms; labels stay fixed and readable.
      const peakHeight = Math.min(start.height, goal.height) * .79;
      const peak = {
        x: Math.min(start.x, goal.x),
        y: goal.y + (goal.height - peakHeight) / 2,
        width: Math.max(start.x + start.width, goal.x + goal.width) - Math.min(start.x, goal.x),
        height: peakHeight,
      };
      const overshoot = {
        x: goal.x + goal.width * .02,
        y: goal.y - goal.height * .035,
        width: goal.width * .96, height: goal.height * 1.07,
      };
      const began = performance.now();
      const ease = (t) => 1 - Math.pow(1 - t, 3);
      const smooth = (t) => t * t * (3 - 2 * t);
      const mix = (a, b, t) => a + (b - a) * t;
      slider.bar.setAttribute("data-venue-moving", "");
      const tick = (now) => {
        if (venueSlider !== slider || !slider.bar.isConnected) return;
        const progress = Math.min(1, Math.max(0, (now - began) / 640));
        const [from, to, phase] = progress < .42
          ? [start, peak, ease(progress / .42)]
          : progress < .82 ? [peak, overshoot, ease((progress - .42) / .4)]
            : [overshoot, goal, ease((progress - .82) / .18)];
        const pose = Object.fromEntries(["x", "y", "width", "height"].map((key) => [key, mix(from[key], to[key], phase)]));
        // Show the 50/50 blend while the stretched background spans both choices.
        const colorProgress = progress < .36 ? smooth(progress / .36) * .5
          : progress <= .64 ? .5 : .5 + smooth((progress - .64) / .36) * .5;
        pose.color = start.color.map((value, index) => mix(value, goal.color[index], colorProgress));
        paintVenue(slider, pose);
        if (progress < 1) slider.frame = requestAnimationFrame(tick);
        else {
          paintVenue(slider, goal);
          slider.bar.removeAttribute("data-venue-moving");
        }
      };
      slider.frame = requestAnimationFrame(tick);
    }

    function syncVenueSlider(bar, animated = false) {
      if (venueSlider?.bar !== bar || !venueSlider?.indicator.isConnected) {
        destroy();
        if (!bar) return;
        const indicator = document.createElement("span");
        indicator.className = "ra-venue-indicator";
        indicator.setAttribute("aria-hidden", "true");
        bar.prepend(indicator);
        bar.dataset.venueSlider = "true";
        const slider = { bar, indicator, frame: 0, target: null, pose: null };
        venueSlider = slider;
        let width = bar.offsetWidth;
        let height = bar.offsetHeight;
        if (typeof ResizeObserver === "function") {
          slider.observer = new ResizeObserver(() => {
            if (width === bar.offsetWidth && height === bar.offsetHeight) return;
            width = bar.offsetWidth; height = bar.offsetHeight;
            const selected = [...bar.querySelectorAll("a[data-meet]")].find((link) => link.dataset.meet === slider.target);
            moveVenue(selected, false);
          });
          slider.observer.observe(bar);
        }
      }
      const selected = bar?.querySelector('[aria-current="page"]');
      if (!selected) {
        if (venueSlider) {
          cancelAnimationFrame(venueSlider.frame);
          venueSlider.indicator.hidden = true;
          venueSlider.target = null;
          bar.removeAttribute("data-venue-moving");
          bar.querySelectorAll("[data-venue-target]").forEach((link) => link.removeAttribute("data-venue-target"));
        }
      } else if (venueSlider.target !== selected.dataset.meet || !venueSlider.pose) moveVenue(selected, animated);
    }

    return { sync: syncVenueSlider, move: moveVenue, destroy };
  };
})();
