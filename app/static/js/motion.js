(() => {
  const gallery = document.querySelector(".hero-photo-scroller");
  if (!gallery) return;

  const frame = gallery.closest(".hero-photo-frame");
  const track = gallery.querySelector(".hero-photo-track");
  const toggle = frame.querySelector(".hero-photo-toggle");
  const photos = Array.from(track.children);
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const sizes = new WeakMap();
  const scales = new WeakMap();
  let configuredMotion = motion.matches;
  let loop = null;
  let position = 0;
  let velocity = 0;
  let dragging = null;
  let touching = false;
  let hovering = false;
  let focused = false;
  let paused = false;
  let resumeAt = 0;
  let lastFrame = 0;
  let animationFrame = null;

  function setPosition(value) {
    if (loop) {
      const start = photos[0].offsetLeft;
      const end = loop.after.offsetLeft;
      const direction = value >= end ? -1 : value < start ? 1 : 0;
      if (direction) {
        gallery.scrollLeft = value;
        const centre = gallery.getBoundingClientRect().left + gallery.clientWidth / 2;
        const items = Array.from(track.children);
        const index = items.reduce((best, photo, i) => {
          const rect = photo.getBoundingClientRect();
          return Math.abs(rect.left + rect.width / 2 - centre) <
            Math.abs(best.centre - centre)
            ? { index: i, centre: rect.left + rect.width / 2 } : best;
        }, { index: 0, centre: Infinity }).index;
        const anchor = items[index];
        const counterpart = items[index + direction * photos.length];
        if (counterpart) {
          const rect = anchor.getBoundingClientRect();
          const target = rect.left + rect.width / 2;
          for (let i = 0; i < 4; i++) {
            const other = counterpart.getBoundingClientRect();
            gallery.scrollLeft += other.left + other.width / 2 - target;
            updateSizes(false);
          }
          const other = counterpart.getBoundingClientRect();
          value = gallery.scrollLeft + other.left + other.width / 2 - target;
        }
      }
    }
    position = value;
    gallery.scrollLeft = value;
    requestUpdate();
  }

  function delayDrift() {
    resumeAt = performance.now() + 2000;
  }

  function requestUpdate() {
    if (animationFrame === null) animationFrame = requestAnimationFrame(tick);
  }

  function updateSizes(keepPosition = true) {
    const row = gallery.getBoundingClientRect();
    const centre = row.left + row.width / 2;
    const halfWidth = row.width / 2;
    if (!halfWidth) return false;
    const measurements = Array.from(track.children, (photo) => ({
      photo,
      rect: photo.getBoundingClientRect(),
    }));
    const anchor = measurements.reduce((closest, item) => {
      const distance = Math.abs(item.rect.left + item.rect.width / 2 - centre);
      return !closest || distance < closest.distance ? { ...item, distance } : closest;
    }, null);
    let changed = false;
    for (const { photo, rect } of measurements) {
      const size = sizes.get(photo);
      if (!size) continue;
      const distance = Math.min(1, Math.abs(rect.left + rect.width / 2 - centre) / halfWidth);
      const scale = 0.7 + 0.3 * (0.5 - 0.5 * Math.cos(Math.PI * distance));
      if (Math.abs((scales.get(photo) ?? 1) - scale) < 0.001) continue;
      photo.style.width = `${size.width * scale}px`;
      photo.style.height = `${size.height * scale}px`;
      scales.set(photo, scale);
      changed = true;
    }
    if (changed && keepPosition && anchor && (loop || gallery.scrollLeft > 0)) {
      const after = anchor.photo.getBoundingClientRect();
      position += after.left + after.width / 2 - anchor.rect.left - anchor.rect.width / 2;
      gallery.scrollLeft = position;
      if (Math.abs(gallery.scrollLeft - position) > 1) position = gallery.scrollLeft;
    }
    return changed;
  }

  function configure() {
    configuredMotion = motion.matches;
    track.querySelectorAll("[data-hero-clone]").forEach((photo) => photo.remove());
    track.classList.remove("is-looping");
    loop = null;
    velocity = 0;
    for (const photo of photos) {
      photo.style.width = "";
      photo.style.height = "";
      scales.set(photo, 1);
      if (photo.naturalWidth && photo.naturalHeight) {
        const rect = photo.getBoundingClientRect();
        const style = getComputedStyle(photo);
        sizes.set(photo, {
          width: rect.width - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth),
          height: rect.height - parseFloat(style.borderTopWidth) - parseFloat(style.borderBottomWidth),
        });
      } else {
        sizes.delete(photo);
      }
    }
    position = gallery.scrollLeft;
    for (let i = 0; i < 4; i++) updateSizes(false);
    const canLoop = gallery.clientWidth > 0 && photos.length >= 2 && !motion.matches &&
      photos.every((photo) => photo.naturalWidth && photo.naturalHeight);
    toggle.hidden = !canLoop;
    if (!canLoop) {
      position = gallery.scrollLeft;
      requestUpdate();
      return;
    }

    track.classList.add("is-looping");
    const makeClone = (photo) => {
      const clone = photo.cloneNode(true);
      clone.dataset.heroClone = "";
      clone.setAttribute("aria-hidden", "true");
      clone.alt = "";
      sizes.set(clone, sizes.get(photo));
      scales.set(clone, scales.get(photo));
      return clone;
    };
    const before = photos.map(makeClone);
    track.prepend(...before);
    const after = photos.map(makeClone);
    track.append(...after);
    const cycle = photos[0].offsetLeft - before[0].offsetLeft;
    if (cycle <= 0) {
      before.concat(after).forEach((photo) => photo.remove());
      track.classList.remove("is-looping");
      toggle.hidden = true;
      requestUpdate();
      return;
    }
    const groups = Math.ceil(gallery.clientWidth / (cycle * 0.7));
    for (let i = 1; i < groups; i++) {
      track.prepend(...photos.map(makeClone));
    }
    for (let i = 1; i <= groups; i++) {
      track.append(...photos.map(makeClone));
    }
    loop = { after: after[0] };
    setPosition(photos[0].offsetLeft);
    delayDrift();
    lastFrame = 0;
    requestUpdate();
  }

  function tick(time) {
    animationFrame = null;
    if (configuredMotion !== motion.matches) configure();
    const elapsed = lastFrame ? Math.min((time - lastFrame) / 1000, 0.05) : 0;
    lastFrame = time;
    if (loop && !motion.matches && !dragging) {
      if (Math.abs(velocity) > 5) {
        setPosition(position + velocity * elapsed);
        velocity *= Math.exp(-5 * elapsed);
      } else {
        velocity = 0;
        if (!paused && !hovering && !focused && !touching && time >= resumeAt) {
          setPosition(position + 30 * elapsed);
        }
      }
    }
    const changed = updateSizes();
    if ((loop && !motion.matches) || changed) requestUpdate();
  }

  gallery.addEventListener("scroll", () => {
    if (Math.abs(gallery.scrollLeft - position) > 1) {
      position = gallery.scrollLeft;
      if (loop && (position < photos[0].offsetLeft || position >= loop.after.offsetLeft)) {
        setPosition(position);
      }
    }
    requestUpdate();
  });
  gallery.addEventListener("dragstart", (event) => event.preventDefault());
  gallery.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.pointerType !== "mouse" || event.button !== 0) return;
    velocity = 0;
    dragging = { x: event.clientX, time: performance.now(), movedAt: 0 };
    position = gallery.scrollLeft;
    gallery.setPointerCapture(event.pointerId);
    gallery.classList.add("is-dragging");
  });
  gallery.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    const now = performance.now();
    const delta = dragging.x - event.clientX;
    const elapsed = now - dragging.time;
    if (elapsed > 0) velocity = Math.max(-1800, Math.min(1800, delta * 1000 / elapsed));
    setPosition(position + delta);
    dragging = { x: event.clientX, time: now, movedAt: now };
  });
  const stopDragging = () => {
    if (!dragging) return;
    if (motion.matches || performance.now() - dragging.movedAt > 100) velocity = 0;
    dragging = null;
    gallery.classList.remove("is-dragging");
    delayDrift();
  };
  gallery.addEventListener("pointerup", stopDragging);
  gallery.addEventListener("pointercancel", () => {
    stopDragging();
    velocity = 0;
  });
  gallery.addEventListener("lostpointercapture", stopDragging);
  gallery.addEventListener("touchstart", () => {
    touching = true;
    velocity = 0;
  }, { passive: true });
  const stopTouching = (event) => {
    touching = event.touches.length > 0;
    if (!touching) {
      position = gallery.scrollLeft;
      delayDrift();
    }
  };
  gallery.addEventListener("touchend", stopTouching, { passive: true });
  gallery.addEventListener("touchcancel", stopTouching, { passive: true });
  gallery.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    velocity = 0;
    setPosition(gallery.scrollLeft + (event.key === "ArrowRight" ? 120 : -120));
    delayDrift();
  });
  frame.addEventListener("mouseenter", () => { hovering = true; });
  frame.addEventListener("mouseleave", () => {
    hovering = false;
    delayDrift();
  });
  frame.addEventListener("focusin", (event) => {
    focused = event.target.matches(":focus-visible");
  });
  frame.addEventListener("focusout", (event) => {
    if (!frame.contains(event.relatedTarget)) {
      focused = false;
      delayDrift();
    }
  });
  toggle.addEventListener("click", () => {
    paused = !paused;
    toggle.textContent = paused ? "Play photos" : "Pause photos";
    velocity = 0;
    delayDrift();
  });
  window.addEventListener("resize", configure);
  motion.addEventListener("change", () => configure());
  photos.forEach((photo) => {
    photo.addEventListener("load", configure);
    photo.addEventListener("error", configure);
  });
  configure();
})();
