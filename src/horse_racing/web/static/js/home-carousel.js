// Each refreshed dashboard owns its own timer and event subscriptions.
customElements.define("home-carousel", class extends HTMLElement {
  connectedCallback() {
    const slides = [...this.querySelectorAll(".mag-slide")];
    if (slides.length < 2) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const toggle = this.querySelector("[data-autoplay]");
    const steps = this.querySelectorAll(".mag-position i");
    const count = this.querySelector(".mag-position b");
    const status = this.querySelector('[role="status"]');
    const controller = new AbortController();
    const on = (target, name, handler) => {
      target.addEventListener(name, handler, { signal: controller.signal });
    };
    let current = slides.findIndex((slide) => !slide.inert);
    let paused = motion.matches || toggle.classList.contains("paused");
    let hovering = this.matches(":hover") && matchMedia("(hover: hover)").matches;
    let start = null;
    let timer;

    function schedule() {
      clearTimeout(timer);
      if (paused || hovering || start || document.hidden) return;
      timer = setTimeout(() => move(1, false), 8000);
    }

    function move(delta, manual = true) {
      slides[current].inert = true;
      steps[current].classList.remove("current");
      current = (current + delta + slides.length) % slides.length;
      slides[current].inert = false;
      steps[current].classList.add("current");
      count.textContent = String(current + 1).padStart(2, "0");
      if (manual) {
        status.textContent = (current + 1) + " / " + slides.length + " " +
          slides[current].querySelector("h2").innerText;
      }
      schedule();
    }

    function pause(value) {
      paused = value;
      toggle.classList.toggle("paused", paused);
      toggle.setAttribute("aria-label", paused ? "자동 전환 시작" : "자동 전환 일시 정지");
      schedule();
    }

    on(toggle, "click", () => pause(!paused));
    on(this.querySelector("[data-previous]"), "click", () => move(-1));
    on(this.querySelector("[data-next]"), "click", () => move(1));
    on(this, "pointerenter", (event) => {
      if (event.pointerType === "mouse") {
        hovering = true;
        schedule();
      }
    });
    on(this, "pointerleave", () => {
      hovering = false;
      schedule();
    });
    on(this, "focusin", (event) => {
      if (event.target.matches(":focus-visible") || event.target.closest(".mag-slide")) pause(true);
    });
    on(this, "keydown", (event) => {
      if (!event.target.closest(".mag-rotation") || event.altKey || event.metaKey || event.ctrlKey) return;
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        move(event.key === "ArrowLeft" ? -1 : 1);
      }
    });
    on(this, "pointerdown", (event) => {
      if (event.pointerType !== "touch" || !event.isPrimary || event.target.closest("button")) return;
      start = event;
      schedule();
    });
    on(this, "pointercancel", () => {
      start = null;
      schedule();
    });
    on(this, "pointerup", (event) => {
      if (!start || event.pointerId !== start.pointerId) return;
      const dx = event.clientX - start.clientX;
      const dy = event.clientY - start.clientY;
      start = null;
      if (Math.abs(dx) > Math.max(45, Math.abs(dy) * 1.5)) move(dx > 0 ? -1 : 1);
      else schedule();
    });
    on(document, "visibilitychange", schedule);
    on(motion, "change", () => { if (motion.matches) pause(true); });
    this.querySelector(".mag-rotation").hidden = false;
    pause(paused);
    this.cleanup = () => {
      controller.abort();
      clearTimeout(timer);
    };
  }

  disconnectedCallback() {
    this.cleanup?.();
  }
});
