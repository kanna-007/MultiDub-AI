/**
 * MultiDub AI — Motion & UI Animation Helpers (WAAPI Spring Engine)
 * Uses native Web Animations API and IntersectionObserver for silky
 * 60fps page transitions, staggered reveals, modal popovers, and toasts.
 */
(function (global) {
  const SPRING_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';
  const prefersReduced = () =>
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function animateViewEnter(el) {
    if (!el || prefersReduced() || typeof el.animate !== 'function') return;
    el.animate(
      [
        { opacity: 0, transform: 'translateY(10px)' },
        { opacity: 1, transform: 'translateY(0)' },
      ],
      { duration: 320, easing: SPRING_EASING, fill: 'both' }
    );
  }

  function animateStagger(container, selector = '.stagger-card', delayStep = 45) {
    if (!container || prefersReduced() || typeof container.animate !== 'function') return;
    const nodes = container.querySelectorAll(selector);
    nodes.forEach((node, idx) => {
      const delay = Math.min(idx * delayStep, 320);
      node.animate(
        [
          { opacity: 0, transform: 'translateY(12px) scale(0.985)' },
          { opacity: 1, transform: 'translateY(0) scale(1)' },
        ],
        { duration: 340, delay, easing: SPRING_EASING, fill: 'both' }
      );
    });
  }

  function animateModalOpen(panel) {
    if (!panel || prefersReduced() || typeof panel.animate !== 'function') return;
    panel.animate(
      [
        { opacity: 0, transform: 'scale(0.96) translateY(8px)' },
        { opacity: 1, transform: 'scale(1) translateY(0)' },
      ],
      { duration: 240, easing: SPRING_EASING, fill: 'both' }
    );
  }

  function initScrollReveals() {
    const items = document.querySelectorAll('.reveal-on-scroll');
    if (!items.length) return;
    if (prefersReduced() || !('IntersectionObserver' in window)) {
      items.forEach((i) => i.classList.add('is-visible'));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -24px 0px' }
    );
    items.forEach((item) => io.observe(item));
  }

  function showToast(message, type = 'info') {
    const host = document.getElementById('toastContainer');
    if (!host) return;
    const styles = {
      success: 'bg-white border-emerald-200 text-emerald-800',
      error: 'bg-white border-rose-200 text-rose-800',
      warning: 'bg-white border-amber-200 text-amber-800',
      info: 'bg-white border-[#E8E8EF] text-[#17172B]',
    };
    const dot = {
      success: 'bg-emerald-500',
      error: 'bg-rose-500',
      warning: 'bg-amber-500',
      info: 'bg-[#7047EB]',
    };

    const toast = document.createElement('div');
    toast.className = `pointer-events-auto flex items-center gap-2.5 px-4 py-3 rounded-xl border shadow-lg text-xs font-medium max-w-sm ${styles[type] || styles.info}`;
    toast.innerHTML = `<span class="w-2 h-2 rounded-full shrink-0 ${dot[type] || dot.info}"></span><span class="flex-1"></span>`;
    toast.querySelector('span:last-child').textContent = message;
    host.appendChild(toast);

    if (!prefersReduced() && typeof toast.animate === 'function') {
      toast.animate(
        [
          { opacity: 0, transform: 'translateX(16px) scale(0.96)' },
          { opacity: 1, transform: 'translateX(0) scale(1)' },
        ],
        { duration: 240, easing: SPRING_EASING, fill: 'both' }
      );
    }

    setTimeout(() => {
      if (!prefersReduced() && typeof toast.animate === 'function') {
        const anim = toast.animate(
          [
            { opacity: 1, transform: 'translateX(0)' },
            { opacity: 0, transform: 'translateX(12px)' },
          ],
          { duration: 200, easing: 'ease-in', fill: 'forwards' }
        );
        anim.onfinish = () => toast.remove();
      } else {
        toast.remove();
      }
    }, 3800);
  }

  global.MultiDubMotion = {
    animateViewEnter,
    animateStagger,
    animateModalOpen,
    initScrollReveals,
    showToast,
  };
})(window);
