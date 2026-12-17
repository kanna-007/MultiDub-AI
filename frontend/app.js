const API_BASE = '/api';

const LANG_FLAGS = {
  en: '🇺🇸',
  hi: '🇮🇳',
  te: '🇮🇳',
  ta: '🇮🇳',
  kn: '🇮🇳',
  es: '🇪🇸',
  fr: '🇫🇷',
  de: '🇩🇪',
  it: '🇮🇹',
  pt: '🇧🇷',
  ja: '🇯🇵',
  zh: '🇨🇳',
  ko: '🇰🇷',
  ru: '🇷🇺',
  ar: '🇸🇦',
  nl: '🇳🇱',
  pl: '🇵🇱',
  tr: '🇹🇷',
  sv: '🇸🇪',
  vi: '🇻🇳',
  id: '🇮🇩',
  el: '🇬🇷',
};

const LANDING_DEMO_SAMPLES = {
  es: {
    title: '🇪🇸 Dubbed (Spanish)',
    badge: 'Cloning Ready • Lip-Synced',
    text: '"Bienvenidos a nuestra demostración de producto. El doblaje multilingüe llega a audiencias globales sin problemas."',
  },
  hi: {
    title: '🇮🇳 Dubbed (Hindi)',
    badge: 'Cloning Ready • Lip-Synced',
    text: '"हमारे उत्पाद प्रदर्शन में आपका स्वागत है। बहुभाषी डबिंग से वैश्विक दर्शकों तक आसानी से पहुँचा जा सकता है।"',
  },
  fr: {
    title: '🇫🇷 Dubbed (French)',
    badge: 'Cloning Ready • Lip-Synced',
    text: '"Bienvenue dans notre démonstration de produit. Le doublage multilingue touche des publics mondiaux facilement."',
  },
  te: {
    title: '🇮🇳 Dubbed (Telugu)',
    badge: 'Synthetic Fallback • Lip-Synced',
    text: '"మా ఉత్పత్తి ప్రదర్శనకు స్వాగతం. బహుభాషా డబ్బింగ్ ద్వారా ప్రపంచవ్యాప్తంగా ప్రేక్షకులను చేరుకోవచ్చు."',
  },
};

const state = {
  view: 'landing',
  authMode: 'login',
  authToken: localStorage.getItem('multidub_token') || null,
  currentUser: null,
  jobId: null,
  currentJob: null,
  languages: [],
  samples: [],
  dashboardData: { jobs: [], stats: {} },
  selectedTargets: new Set(),
  pollInterval: null,
  activeComparisonLang: null,
  inFlightAction: false,
  lastTranslationHash: null,
  lastAudioHash: null,
  lastComparisonHash: null,
};

function getFlag(code) {
  return LANG_FLAGS[(code || '').toLowerCase()] || '🌐';
}

// ============================================================================
// INITIALIZATION & ROUTING
// ============================================================================
document.addEventListener('DOMContentLoaded', async () => {
  lucide.createIcons();
  if (window.MultiDubMotion) {
    window.MultiDubMotion.initScrollReveals();
  }
  await checkAuthSession();
  await Promise.all([loadLanguageRegistry(), loadSampleClips()]);
  setupEventListeners();
  handleInitialRoute();
  window.addEventListener('hashchange', handleInitialRoute);
});

function handleInitialRoute() {
  const hash = (window.location.hash || '').replace(/^#\/?/, '');
  if (hash === 'dashboard') {
    navigateTo('dashboard', null, false);
  } else if (hash === 'studio') {
    navigateTo('studio', null, false);
  } else if (hash === 'login') {
    navigateTo('auth', 'login', false);
  } else if (hash === 'register') {
    navigateTo('auth', 'register', false);
  } else {
    navigateTo('landing', null, false);
  }
}

window.navigateTo = function (view, subMode = null, updateHash = true) {
  state.view = view;
  const views = {
    landing: document.getElementById('view-landing'),
    dashboard: document.getElementById('view-dashboard'),
    auth: document.getElementById('view-auth'),
    studio: document.getElementById('view-studio'),
  };

  Object.entries(views).forEach(([k, el]) => {
    if (!el) return;
    if (k === view) {
      el.classList.remove('hidden');
      if (window.MultiDubMotion) window.MultiDubMotion.animateViewEnter(el);
    } else {
      el.classList.add('hidden');
    }
  });

  // Update active top nav pill styling
  document.querySelectorAll('.nav-pill').forEach((btn) => {
    const target = btn.dataset.nav;
    if (target === view) {
      btn.classList.add('bg-[#F2EEFF]', 'text-[#7047EB]', 'font-semibold');
      btn.classList.remove('text-[#77778A]');
    } else {
      btn.classList.remove('bg-[#F2EEFF]', 'text-[#7047EB]', 'font-semibold');
      btn.classList.add('text-[#77778A]');
    }
  });

  if (updateHash) {
    const targetHash = view === 'auth' ? `#/${subMode || state.authMode}` : `#/${view}`;
    if (window.location.hash !== targetHash) {
      history.replaceState(null, '', targetHash);
    }
  }

  if (view === 'auth') {
    setAuthMode(subMode || 'login');
  } else if (view === 'dashboard') {
    refreshDashboard();
  } else if (view === 'landing') {
    if (window.MultiDubMotion) window.MultiDubMotion.initScrollReveals();
  }

  window.scrollTo({ top: 0, behavior: 'smooth' });
  lucide.createIcons();
};

window.scrollToLandingSection = function (sectionId) {
  if (state.view !== 'landing') {
    navigateTo('landing');
    setTimeout(() => {
      document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth' });
    }, 80);
  } else {
    document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth' });
  }
};

window.toggleMobileNav = function (forceClose = false) {
  const drawer = document.getElementById('mobileNavDrawer');
  if (!drawer) return;
  if (forceClose) {
    drawer.classList.add('hidden');
  } else {
    drawer.classList.toggle('hidden');
  }
};

window.openStudioFreshOrCurrent = function () {
  if (!state.jobId) {
    startNewProjectInStudio();
  } else {
    navigateTo('studio');
  }
};

window.startNewProjectInStudio = function () {
  resetStudioSession();
  navigateTo('studio');
};

window.toggleFaq = function (btn) {
  const item = btn.closest('.faq-item');
  if (item) item.classList.toggle('open');
};

window.switchLandingDemo = function (code, btnEl) {
  const sample = LANDING_DEMO_SAMPLES[code];
  if (!sample) return;
  document.getElementById('demoTargetTitle').textContent = sample.title;
  document.getElementById('demoTargetBadge').textContent = sample.badge;
  document.getElementById('demoTargetTranscript').textContent = sample.text;

  document.querySelectorAll('.demo-lang-btn').forEach((b) => {
    b.className = 'demo-lang-btn px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F4F4F9] text-[#77778A] hover:text-[#17172B] transition';
  });
  if (btnEl) {
    btnEl.className = 'demo-lang-btn px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#7047EB] text-white transition';
  }
};

window.loadSampleFromLanding = function (sampleId) {
  startNewProjectInStudio();
  loadSample(sampleId);
};

// ============================================================================
// AUTHENTICATION (Workspace Sign In & Registration)
// ============================================================================
async function checkAuthSession() {
  if (!state.authToken) {
    renderAuthHeader();
    return;
  }
  try {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: { Authorization: `Bearer ${state.authToken}` },
    });
    if (res.ok) {
      const data = await res.json();
      if (data.authenticated && data.user) {
        state.currentUser = data.user;
      } else {
        state.authToken = null;
        localStorage.removeItem('multidub_token');
      }
    }
  } catch (err) {
    console.warn('Auth check skipped:', err);
  }
  renderAuthHeader();
}

function renderAuthHeader() {
  const loggedOut = document.getElementById('navAuthLoggedOut');
  const loggedIn = document.getElementById('navAuthLoggedIn');
  const mobileAuth = document.getElementById('mobileAuthRow');
  const dashUser = document.getElementById('dashSidebarUser');
  const dashTitle = document.getElementById('dashWelcomeTitle');

  if (state.currentUser) {
    loggedOut.classList.add('hidden');
    loggedIn.classList.remove('hidden');
    loggedIn.classList.add('flex');
    const initials = (state.currentUser.name || 'U')
      .split(/\s+/)
      .slice(0, 2)
      .map((s) => s[0]?.toUpperCase() || '')
      .join('') || 'U';
    document.getElementById('navUserInitials').textContent = initials;
    document.getElementById('navUserName').textContent = state.currentUser.name;
    if (dashUser) dashUser.textContent = state.currentUser.name;
    if (dashTitle) dashTitle.textContent = `Welcome back, ${state.currentUser.name}`;
    if (mobileAuth) {
      mobileAuth.innerHTML = `<button type="button" onclick="logoutUser(); toggleMobileNav(true);" class="flex-1 py-2 rounded-xl text-xs font-semibold btn-secondary-light text-rose-600">Sign Out (${escapeHtml(state.currentUser.name)})</button>`;
    }
  } else {
    loggedOut.classList.remove('hidden');
    loggedIn.classList.add('hidden');
    loggedIn.classList.remove('flex');
    if (dashUser) dashUser.textContent = 'Local Guest Workspace';
    if (dashTitle) dashTitle.textContent = 'Welcome to MultiDub AI';
    if (mobileAuth) {
      mobileAuth.innerHTML = `
        <button type="button" onclick="navigateTo('auth', 'login'); toggleMobileNav(true);" class="flex-1 py-2 rounded-xl text-xs font-semibold btn-secondary-light">Sign In</button>
        <button type="button" onclick="navigateTo('auth', 'register'); toggleMobileNav(true);" class="flex-1 py-2 rounded-xl text-xs font-semibold btn-gradient">Create Account</button>
      `;
    }
  }
}

window.setAuthMode = function (mode) {
  state.authMode = mode === 'register' ? 'register' : 'login';
  const isReg = state.authMode === 'register';

  document.getElementById('authHeading').textContent = isReg ? 'Create your account' : 'Welcome back';
  document.getElementById('authSubheading').textContent = isReg
    ? 'Start dubbing and managing your multilingual video projects'
    : 'Sign in to manage your MultiDub AI workspace and projects';
  document.getElementById('btnAuthSubmit').textContent = isReg ? 'Create Account' : 'Sign In';

  const tabLogin = document.getElementById('authTabLogin');
  const tabReg = document.getElementById('authTabRegister');
  if (isReg) {
    tabReg.className = 'py-2 rounded-lg text-xs font-bold transition bg-white text-[#17172B] shadow-sm';
    tabLogin.className = 'py-2 rounded-lg text-xs font-bold transition text-[#77778A]';
  } else {
    tabLogin.className = 'py-2 rounded-lg text-xs font-bold transition bg-white text-[#17172B] shadow-sm';
    tabReg.className = 'py-2 rounded-lg text-xs font-bold transition text-[#77778A]';
  }

  document.getElementById('authNameGroup').classList.toggle('hidden', !isReg);
  document.getElementById('authConfirmGroup').classList.toggle('hidden', !isReg);
  document.getElementById('authValidationMsg').classList.add('hidden');
};

window.togglePasswordField = function (inputId, btn) {
  const input = document.getElementById(inputId);
  if (!input) return;
  const showing = input.type === 'text';
  input.type = showing ? 'password' : 'text';
  const icon = btn.querySelector('i');
  if (icon) {
    icon.setAttribute('data-lucide', showing ? 'eye' : 'eye-off');
    lucide.createIcons();
  }
};

function showAuthValidation(msg, isError = true) {
  const box = document.getElementById('authValidationMsg');
  box.textContent = msg;
  box.className = isError
    ? 'p-3 rounded-xl text-xs font-semibold border border-rose-200 bg-rose-50 text-rose-700'
    : 'p-3 rounded-xl text-xs font-semibold border border-emerald-200 bg-emerald-50 text-emerald-700';
  box.classList.remove('hidden');
}

window.handleAuthSubmit = async function (event) {
  event.preventDefault();
  const isReg = state.authMode === 'register';
  const name = document.getElementById('authNameInput').value.trim();
  const email = document.getElementById('authEmailInput').value.trim();
  const password = document.getElementById('authPasswordInput').value;
  const confirm = document.getElementById('authConfirmInput').value;

  if (isReg && name.length < 2) {
    showAuthValidation('Please enter your full name (at least 2 characters).');
    return;
  }
  if (!email || !email.includes('@') || !email.split('@')[1]?.includes('.')) {
    showAuthValidation('Please enter a valid email address.');
    return;
  }
  if (password.length < 6) {
    showAuthValidation('Password must be at least 6 characters long.');
    return;
  }
  if (isReg && password !== confirm) {
    showAuthValidation('Passwords do not match. Please verify both fields.');
    return;
  }

  const submitBtn = document.getElementById('btnAuthSubmit');
  submitBtn.disabled = true;
  try {
    const endpoint = isReg ? `${API_BASE}/auth/register` : `${API_BASE}/auth/login`;
    const body = isReg ? { name, email, password } : { email, password };
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      showAuthValidation(data.detail || 'Authentication failed.');
      return;
    }

    state.authToken = data.token;
    state.currentUser = data.user;
    localStorage.setItem('multidub_token', data.token);
    renderAuthHeader();
    showAuthValidation(data.message || 'Signed in!', false);
    if (window.MultiDubMotion) {
      window.MultiDubMotion.showToast(`Welcome, ${data.user.name}!`, 'success');
    }
    setTimeout(() => navigateTo('dashboard'), 450);
  } catch (err) {
    showAuthValidation(`Network error: ${err.message}`);
  } finally {
    submitBtn.disabled = false;
  }
};

window.logoutUser = async function () {
  try {
    if (state.authToken) {
      await fetch(`${API_BASE}/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${state.authToken}` },
      });
    }
  } catch (_) {}
  state.authToken = null;
  state.currentUser = null;
  localStorage.removeItem('multidub_token');
  renderAuthHeader();
  if (window.MultiDubMotion) window.MultiDubMotion.showToast('Signed out cleanly.', 'info');
};

// ============================================================================
// LANGUAGE REGISTRY & LANDING LANGUAGE GRID
// ============================================================================
async function loadLanguageRegistry() {
  try {
    const res = await fetch(`${API_BASE}/languages`);
    const data = await res.json();
    state.languages = data.languages || [];
    renderRegistryModalTable();
    renderLandingLanguagesGrid('all');
    populateSourceLanguageDropdown();
    renderTargetLanguageGrid();
  } catch (err) {
    console.error('Failed to load language registry:', err);
  }
}

window.filterLandingLanguages = function (mode, btnEl) {
  document.querySelectorAll('.landing-lang-filter').forEach((b) => {
    b.className = 'landing-lang-filter px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-white border border-[#E8E8EF] text-[#77778A] hover:text-[#17172B] transition';
  });
  if (btnEl) {
    btnEl.className = 'landing-lang-filter px-3.5 py-1.5 rounded-xl text-xs font-semibold bg-[#7047EB] text-white transition';
  }
  renderLandingLanguagesGrid(mode);
};

function renderLandingLanguagesGrid(filterMode = 'all') {
  const grid = document.getElementById('landingLanguagesGrid');
  if (!grid) return;
  const list = state.languages.filter((l) => {
    if (filterMode === 'cloning') return l.voice_cloning_supported;
    if (filterMode === 'fallback') return !l.voice_cloning_supported;
    return true;
  });

  grid.innerHTML = list
    .map((lang) => {
      const badge = lang.voice_cloning_supported
        ? `<span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">Voice Cloning</span>`
        : `<span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">Synthetic Voice</span>`;
      return `
        <div class="stagger-card saas-card p-3.5 space-y-2 hover:border-[#7047EB]/40">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="text-xs font-bold text-[#17172B]">${getFlag(lang.code)} ${escapeHtml(lang.name)}</div>
              <div class="text-[11px] text-[#77778A]">${escapeHtml(lang.native_name)}</div>
            </div>
            <span class="text-[10px] font-mono uppercase text-[#77778A]">${escapeHtml(lang.code)}</span>
          </div>
          <div>${badge}</div>
        </div>
      `;
    })
    .join('');

  if (window.MultiDubMotion) window.MultiDubMotion.animateStagger(grid, '.stagger-card', 25);
}

// ============================================================================
// DASHBOARD (Recent Projects, Real Thumbnails & Statistics)
// ============================================================================
window.refreshDashboard = async function () {
  const skel = document.getElementById('dashSkeleton');
  const grid = document.getElementById('dashProjectsGrid');
  const empty = document.getElementById('dashEmptyState');
  if (!grid) return;

  skel?.classList.remove('hidden');
  grid.classList.add('hidden');
  empty?.classList.add('hidden');

  try {
    const res = await fetch(`${API_BASE}/jobs`);
    if (!res.ok) throw new Error('Could not load dashboard jobs');
    state.dashboardData = await res.json();
    const st = state.dashboardData.stats || {};
    document.getElementById('statTotalProjects').textContent = st.total_projects ?? 0;
    document.getElementById('statCompletedProjects').textContent = st.completed_projects ?? 0;
    document.getElementById('statExportedTracks').textContent = st.total_exported_videos ?? 0;
    document.getElementById('statProcessedMinutes').textContent = `${st.total_processed_minutes ?? 0}m`;
  } catch (err) {
    console.error('Dashboard fetch error:', err);
  } finally {
    skel?.classList.add('hidden');
    grid.classList.remove('hidden');
    renderDashboardProjects();
  }
};

window.renderDashboardProjects = function () {
  const grid = document.getElementById('dashProjectsGrid');
  const empty = document.getElementById('dashEmptyState');
  if (!grid) return;

  const query = (document.getElementById('dashSearchInput')?.value || '').trim().toLowerCase();
  const statusFilter = document.getElementById('dashStatusFilter')?.value || 'all';
  const jobs = (state.dashboardData.jobs || []).filter((j) => {
    const matchesSearch = !query || (j.original_filename || '').toLowerCase().includes(query) || j.job_id.toLowerCase().includes(query);
    const matchesStatus = statusFilter === 'all' || j.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  if (jobs.length === 0) {
    grid.innerHTML = '';
    empty?.classList.remove('hidden');
    return;
  }

  empty?.classList.add('hidden');
  grid.innerHTML = jobs
    .map((j) => {
      const badgeStyles = {
        completed: 'bg-emerald-50 text-emerald-700 border-emerald-200',
        failed: 'bg-rose-50 text-rose-700 border-rose-200',
        processing: 'bg-[#F2EEFF] text-[#7047EB] border-[#7047EB]/25',
        ready_for_user: 'bg-amber-50 text-amber-700 border-amber-200',
      };
      const badgeLabels = {
        completed: 'Completed',
        failed: 'Failed',
        processing: 'Processing',
        ready_for_user: 'Awaiting Review',
      };
      const srcBadge = j.source_language ? `${getFlag(j.source_language)} ${j.source_language.toUpperCase()}` : 'Detecting';
      const tgtChips = (j.exported_languages?.length ? j.exported_languages : j.selected_targets || [])
        .map((t) => `<span class="px-2 py-0.5 rounded-md bg-[#F2EEFF] text-[#7047EB] text-[10px] font-bold uppercase">${escapeHtml(t)}</span>`)
        .join('');

      const thumbBlock = j.thumbnail_url
        ? `<img src="${j.thumbnail_url}" alt="Thumbnail" class="w-full h-36 object-cover bg-[#101223]" loading="lazy" />`
        : `<div class="w-full h-36 bg-[#F4F4F9] flex items-center justify-center text-[#77778A]"><i data-lucide="video" class="w-7 h-7"></i></div>`;

      const firstExport = (j.exported_languages || [])[0];
      const dlBtn = firstExport
        ? `<button type="button" onclick="downloadDubbedMp4('${escapeHtml(firstExport)}', '${API_BASE}/jobs/${j.job_id}/video/${firstExport}')" class="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold btn-secondary-light flex items-center gap-1" title="Download dubbed MP4">
             <i data-lucide="download" class="w-3 h-3 text-[#7047EB]"></i> MP4
           </button>`
        : '';

      return `
        <div class="stagger-card saas-card saas-card-interactive overflow-hidden flex flex-col">
          <div class="relative border-b border-[#E8E8EF]">
            ${thumbBlock}
            <span class="absolute bottom-2 left-2 px-2 py-0.5 rounded-md bg-white/90 backdrop-blur-sm border border-[#E8E8EF] text-[10px] font-bold text-[#17172B]">
              ${j.was_trimmed_to_30s ? `${j.source_duration}s → 30s` : `${j.duration}s`}
            </span>
            <span class="absolute top-2 right-2 px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${badgeStyles[j.status] || badgeStyles.ready_for_user}">
              ${badgeLabels[j.status] || 'In Progress'}
            </span>
          </div>
          <div class="p-4 flex-1 flex flex-col justify-between gap-3">
            <div class="space-y-1.5">
              <div class="flex items-start justify-between gap-2">
                <h3 class="text-xs sm:text-sm font-bold text-[#17172B] truncate" title="${escapeHtml(j.original_filename)}">${escapeHtml(j.original_filename)}</h3>
                <span class="text-[10px] font-mono text-[#77778A] shrink-0">#${escapeHtml(j.job_id)}</span>
              </div>
              <div class="text-[11px] text-[#77778A]">${escapeHtml(j.step_name || '')} &bull; Step ${j.current_step}/10</div>
              <div class="flex flex-wrap items-center gap-1.5 pt-1">
                <span class="px-2 py-0.5 rounded-md bg-[#FAFAFC] border border-[#E8E8EF] text-[10px] font-semibold text-[#17172B]">${srcBadge}</span>
                ${tgtChips ? `<span class="text-[#77778A] text-[10px]">&rarr;</span> ${tgtChips}` : ''}
              </div>
            </div>
            <div class="flex items-center justify-between gap-2 pt-2 border-t border-[#E8E8EF]">
              <button type="button" onclick="openJobInStudio('${escapeHtml(j.job_id)}')" class="flex-1 py-1.5 px-3 rounded-xl text-xs font-bold btn-gradient">
                ${j.status === 'completed' ? 'Preview & Export' : 'Open in Studio'}
              </button>
              ${dlBtn}
              <button type="button" onclick="deleteJobFromDashboard('${escapeHtml(j.job_id)}')" class="p-1.5 rounded-lg border border-[#E8E8EF] text-[#77778A] hover:text-rose-600 hover:bg-rose-50 transition" title="Delete Project">
                <i data-lucide="trash-2" class="w-3.5 h-3.5"></i>
              </button>
            </div>
          </div>
        </div>
      `;
    })
    .join('');

  lucide.createIcons();
  if (window.MultiDubMotion) window.MultiDubMotion.animateStagger(grid, '.stagger-card', 35);
};

window.openJobInStudio = async function (jobId) {
  resetStudioSession();
  navigateTo('studio');
  initializeJobSession(jobId);
};

window.deleteJobFromDashboard = async function (jobId) {
  if (!confirm(`Delete project #${jobId} and all associated media from the server?`)) return;
  try {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Delete failed');
    if (state.jobId === jobId) resetStudioSession();
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(`Project #${jobId} deleted.`, 'success');
    await refreshDashboard();
  } catch (err) {
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(err.message, 'error');
  }
};

// ============================================================================
// SAMPLE CLIPS & STUDIO UPLOAD (With Real XHR Progress & Instant Local Preview)
// ============================================================================
async function loadSampleClips() {
  try {
    const res = await fetch(`${API_BASE}/samples`);
    const data = await res.json();
    state.samples = data.samples || [];
    const container = document.getElementById('sampleClipsList');
    if (!container) return;
    container.innerHTML = '';

    state.samples.forEach((sample) => {
      const isNegative = sample.id.includes('noface') || sample.id.includes('multiface');
      const card = document.createElement('div');
      card.className = `p-3.5 rounded-2xl border ${
        isNegative ? 'border-amber-200 bg-amber-50/50' : 'border-[#E8E8EF] bg-[#FAFAFC]'
      } hover:border-[#7047EB]/50 transition flex flex-col gap-1.5`;
      card.innerHTML = `
        <div class="flex items-start justify-between gap-2">
          <div>
            <h4 class="text-xs font-bold text-[#17172B]">${escapeHtml(sample.name)}</h4>
            <span class="text-[11px] font-mono font-semibold ${isNegative ? 'text-amber-700' : 'text-[#7047EB]'}">${escapeHtml(sample.language)}</span>
          </div>
          <button type="button" onclick="loadSample('${escapeHtml(sample.id)}')" class="px-3 py-1.5 rounded-xl text-xs font-bold btn-gradient shrink-0">
            Load Clip
          </button>
        </div>
        <p class="text-[11px] text-[#77778A] leading-snug">${escapeHtml(sample.description)}</p>
        <p class="text-[10px] text-[#77778A] italic">Expected: ${escapeHtml(sample.expected_outcome)}</p>
      `;
      container.appendChild(card);
    });
  } catch (err) {
    console.error('Failed to load samples:', err);
  }
}

function setupEventListeners() {
  const fileInput = document.getElementById('videoFileInput');
  const dropZone = document.getElementById('dropZone');

  fileInput?.addEventListener('change', (e) => {
    if (e.target.files.length > 0) uploadVideoFile(e.target.files[0]);
  });

  dropZone?.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('drag-active');
  });
  dropZone?.addEventListener('dragleave', () => dropZone.classList.remove('drag-active'));
  dropZone?.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('drag-active');
    if (e.dataTransfer.files.length > 0) uploadVideoFile(e.dataTransfer.files[0]);
  });

  // Modal controls
  document.getElementById('btnShowRegistry')?.addEventListener('click', () => {
    const modal = document.getElementById('registryModal');
    const panel = document.getElementById('registryModalPanel');
    modal.classList.remove('hidden');
    if (window.MultiDubMotion) window.MultiDubMotion.animateModalOpen(panel);
  });
  document.getElementById('btnCloseRegistry')?.addEventListener('click', () => {
    document.getElementById('registryModal').classList.add('hidden');
  });
  document.getElementById('registryModal')?.addEventListener('click', (e) => {
    if (e.target.id === 'registryModal') e.target.classList.add('hidden');
  });

  // Close searchable source language dropdown on outside click
  document.addEventListener('click', (e) => {
    const box = document.getElementById('sourceLangCombobox');
    const dd = document.getElementById('sourceLangDropdown');
    if (box && dd && !box.contains(e.target)) dd.classList.add('hidden');
  });

  document.getElementById('btnDiscardJob')?.addEventListener('click', discardCurrentJob);
  document.getElementById('btnResetSession')?.addEventListener('click', () => startNewProjectInStudio());
  document.getElementById('btnStartTranscribe')?.addEventListener('click', startTranscription);
  document.getElementById('btnSaveTranscript')?.addEventListener('click', saveTranscriptAndContinue);
  document.getElementById('btnTranslateSelected')?.addEventListener('click', triggerTranslations);

  const consentBox = document.getElementById('voiceConsentCheckbox');
  const btnGenSpeech = document.getElementById('btnGenerateSpeech');
  consentBox?.addEventListener('change', () => {
    btnGenSpeech.disabled = !consentBox.checked || state.inFlightAction;
  });
  btnGenSpeech?.addEventListener('click', triggerSpeechGeneration);

  document.getElementById('btnGenerateLipSync')?.addEventListener('click', triggerLipSync);

  document.getElementById('btnSyncPlayBoth')?.addEventListener('click', () => {
    const orig = document.getElementById('compOriginalVideo');
    const dub = document.getElementById('compDubbedVideo');
    orig.currentTime = 0;
    dub.currentTime = 0;
    orig.muted = true;
    dub.muted = false;
    orig.play();
    dub.play();
  });

  document.getElementById('btnSyncPauseBoth')?.addEventListener('click', () => {
    document.getElementById('compOriginalVideo').pause();
    document.getElementById('compDubbedVideo').pause();
  });
}

function generateLocalVideoThumbnailAndDuration(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const vid = document.createElement('video');
    vid.preload = 'metadata';
    vid.muted = true;
    vid.playsInline = true;
    let settled = false;
    const finish = (info) => {
      if (settled) return;
      settled = true;
      URL.revokeObjectURL(url);
      resolve(info);
    };
    vid.onloadedmetadata = () => {
      const dur = Number.isFinite(vid.duration) ? vid.duration : null;
      vid.currentTime = Math.min(0.4, (dur || 1) * 0.2);
    };
    vid.onseeked = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = 240;
        canvas.height = 135;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
        finish({ duration: vid.duration, thumbUrl: canvas.toDataURL('image/jpeg', 0.75) });
      } catch (_) {
        finish({ duration: vid.duration, thumbUrl: null });
      }
    };
    vid.onerror = () => finish({ duration: null, thumbUrl: null });
    setTimeout(() => finish({ duration: null, thumbUrl: null }), 1800);
    vid.src = url;
  });
}

async function uploadVideoFile(file) {
  const feedbackCard = document.getElementById('uploadFeedbackCard');
  const nameEl = document.getElementById('uploadFileName');
  const metaEl = document.getElementById('uploadFileMeta');
  const pctEl = document.getElementById('uploadPctLabel');
  const barEl = document.getElementById('uploadProgressBar');
  const thumbEl = document.getElementById('localUploadThumb');

  const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
  feedbackCard.classList.remove('hidden');
  nameEl.textContent = file.name;
  metaEl.textContent = `${sizeMb} MB`;
  pctEl.textContent = '0%';
  barEl.style.width = '0%';
  thumbEl.classList.add('hidden');

  const localMeta = await generateLocalVideoThumbnailAndDuration(file);
  if (localMeta.thumbUrl) {
    thumbEl.src = localMeta.thumbUrl;
    thumbEl.classList.remove('hidden');
  }
  if (localMeta.duration) {
    const durStr = `${localMeta.duration.toFixed(1)}s`;
    metaEl.textContent = localMeta.duration > 30
      ? `${sizeMb} MB • Full duration: ${durStr} (first 30s will be dubbed)`
      : `${sizeMb} MB • Duration: ${durStr}`;
  }

  const formData = new FormData();
  formData.append('file', file);

  try {
    const data = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API_BASE}/upload`, true);
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) {
          const pct = Math.round((ev.loaded / ev.total) * 100);
          pctEl.textContent = `${pct}%`;
          barEl.style.width = `${pct}%`;
        }
      };
      xhr.onload = () => {
        try {
          const json = JSON.parse(xhr.responseText || '{}');
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(json);
          } else {
            reject(new Error(json.detail || 'Upload failed.'));
          }
        } catch (_) {
          reject(new Error(`Upload failed with status ${xhr.status}`));
        }
      };
      xhr.onerror = () => reject(new Error('Network error during file upload.'));
      xhr.send(formData);
    });

    pctEl.textContent = '100%';
    barEl.style.width = '100%';
    if (window.MultiDubMotion) window.MultiDubMotion.showToast('Video uploaded. Analyzing audio & face...', 'success');
    initializeJobSession(data.job_id);
  } catch (err) {
    showError(err.message);
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(err.message, 'error');
  }
}

window.loadSample = async function (sampleId) {
  const formData = new FormData();
  formData.append('sample_id', sampleId);

  try {
    showLoadingBanner(`Loading test clip '${sampleId}'...`);
    const res = await fetch(`${API_BASE}/load-sample`, {
      method: 'POST',
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      showError(data.detail || 'Sample load failed.');
      return;
    }
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(`Loaded '${sampleId}'`, 'success');
    initializeJobSession(data.job_id);
  } catch (err) {
    showError(`Failed to load sample: ${err.message}`);
  }
};

function resetStudioSession() {
  stopPolling();
  state.jobId = null;
  state.currentJob = null;
  state.selectedTargets.clear();
  state.inFlightAction = false;
  state.lastTranslationHash = null;
  state.lastAudioHash = null;
  state.lastComparisonHash = null;

  document.getElementById('studioJobIdBadge').classList.add('hidden');
  document.getElementById('sectionUpload').classList.remove('hidden');
  document.getElementById('uploadFeedbackCard').classList.add('hidden');
  document.getElementById('videoFileInput').value = '';

  ['pipelineProgressCard', 'globalErrorBanner', 'sectionPreviewAndDetect', 'sectionTranscript',
    'sectionTargetsAndTranslations', 'sectionVoiceAndAudio', 'sectionFinalComparison', 'logsSection', 'btnDiscardJob'
  ].forEach((id) => document.getElementById(id)?.classList.add('hidden'));

  const origVid = document.getElementById('originalVideoPlayer');
  if (origVid) {
    origVid.removeAttribute('src');
    delete origVid.dataset.srcLoaded;
  }
  const srcSel = document.getElementById('sourceLangSelect');
  if (srcSel) delete srcSel.dataset.initialized;
  const srcTa = document.getElementById('sourceTranscriptInput');
  if (srcTa) {
    srcTa.value = '';
    delete srcTa.dataset.loaded;
  }
  document.getElementById('voiceConsentCheckbox').checked = false;
  document.getElementById('allowSyntheticFallbackCheckbox').checked = false;
  document.getElementById('selectedTargetCount').textContent = '0';
  document.getElementById('selectedTargetsBar').classList.add('hidden');
  renderTargetLanguageGrid();
}

function initializeJobSession(jobId) {
  state.jobId = jobId;
  document.getElementById('studioJobIdBadge').textContent = `Job #${jobId}`;
  document.getElementById('studioJobIdBadge').classList.remove('hidden');
  document.getElementById('sectionUpload').classList.add('hidden');
  document.getElementById('pipelineProgressCard').classList.remove('hidden');
  const discardBtn = document.getElementById('btnDiscardJob');
  discardBtn.classList.remove('hidden');
  discardBtn.classList.add('flex');
  document.getElementById('logsSection').classList.remove('hidden');
  document.getElementById('globalErrorBanner').classList.add('hidden');

  startPolling();
}

function startPolling() {
  if (state.pollInterval) clearInterval(state.pollInterval);
  pollJobStatus();
  state.pollInterval = setInterval(pollJobStatus, 1200);
}

function stopPolling() {
  if (state.pollInterval) {
    clearInterval(state.pollInterval);
    state.pollInterval = null;
  }
}

async function pollJobStatus() {
  if (!state.jobId) return;
  try {
    const res = await fetch(`${API_BASE}/jobs/${state.jobId}`);
    if (!res.ok) return;
    const job = await res.json();
    state.currentJob = job;
    if (job.status !== 'processing') {
      state.inFlightAction = false;
    }
    renderJobState(job);

    if (job.status === 'failed' || job.status === 'completed') {
      stopPolling();
    }
  } catch (err) {
    console.error('Polling error:', err);
  }
}

// ============================================================================
// REAL-TIME 7-STAGE PIPELINE & JOB STATE RENDERER
// ============================================================================
function updateSevenStagePipeline(job) {
  const step = Number(job.current_step || 1);
  const status = job.status;
  const hasAudio = Object.keys(job.generated_audio || {}).length > 0;
  const hasTrans = Object.keys(job.translations || {}).length > 0;
  const hasVideos = Object.keys(job.final_videos || {}).length > 0;

  // Map authentic backend step/status directly to the 7 stages (no fake progress)
  const states = [
    { num: 1, done: step >= 1, active: false },
    { num: 2, done: Boolean(job.face_check && job.face_check.is_valid) || step > 3, active: status === 'processing' && step <= 3, action: Boolean(job.face_check && job.face_check.selection_required), failed: status === 'failed' && step <= 3 },
    { num: 3, done: Boolean(job.transcript), active: status === 'processing' && step === 4, failed: status === 'failed' && step === 4 },
    { num: 4, done: hasTrans, active: status === 'processing' && step === 6, failed: status === 'failed' && step === 6 },
    { num: 5, done: hasAudio, active: status === 'processing' && step === 7, action: step === 7 && status === 'ready_for_user' && Boolean(job.error), failed: status === 'failed' && step === 7 },
    { num: 6, done: status === 'completed' && hasVideos, active: status === 'processing' && step === 9, failed: status === 'failed' && step === 9 },
    { num: 7, done: status === 'completed' && hasVideos, active: false, failed: status === 'failed' && step >= 10 },
  ];

  states.forEach((st) => {
    const el = document.getElementById(`stage-${st.num}`);
    if (!el) return;
    el.classList.remove('stage-active', 'stage-done', 'stage-failed', 'stage-action');
    const dot = el.querySelector('.stage-dot');
    const sub = el.querySelector('.stage-sub');

    if (st.failed) {
      el.classList.add('stage-failed');
      dot.className = 'stage-dot w-2.5 h-2.5 rounded-full bg-rose-500';
      sub.textContent = 'Failed';
      sub.className = 'stage-sub text-[10px] font-bold text-rose-700';
    } else if (st.done) {
      el.classList.add('stage-done');
      dot.className = 'stage-dot w-2.5 h-2.5 rounded-full bg-emerald-500';
      sub.textContent = 'Completed';
      sub.className = 'stage-sub text-[10px] font-bold text-emerald-700';
    } else if (st.active) {
      el.classList.add('stage-active');
      dot.className = 'stage-dot w-2.5 h-2.5 rounded-full bg-[#7047EB] animate-ping';
      sub.textContent = 'Running...';
      sub.className = 'stage-sub text-[10px] font-bold text-[#7047EB]';
    } else if (st.action) {
      el.classList.add('stage-action');
      dot.className = 'stage-dot w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse';
      sub.textContent = 'Action Needed';
      sub.className = 'stage-sub text-[10px] font-bold text-amber-700';
    } else {
      dot.className = 'stage-dot w-2 h-2 rounded-full bg-[#D7D7E5]';
      sub.textContent = 'Pending';
      sub.className = 'stage-sub text-[10px] text-[#77778A]';
    }
  });
}

function renderJobState(job) {
  document.getElementById('stepCounter').textContent = `Step ${job.current_step} / ${job.total_steps}`;
  document.getElementById('stepTitle').textContent = job.step_name;
  document.getElementById('progressPercent').textContent = `${job.progress_percent}%`;
  document.getElementById('progressBarFill').style.width = `${job.progress_percent}%`;

  const badge = document.getElementById('statusBadge');
  if (job.status === 'processing') {
    badge.textContent = 'Processing...';
    badge.className = 'px-2.5 py-0.5 text-xs font-bold rounded-full bg-[#F2EEFF] text-[#7047EB] border border-[#7047EB]/25 animate-pulse';
  } else if (job.status === 'failed') {
    badge.textContent = 'Failed';
    badge.className = 'px-2.5 py-0.5 text-xs font-bold rounded-full bg-rose-50 text-rose-700 border border-rose-200';
  } else if (job.status === 'completed') {
    badge.textContent = 'Completed';
    badge.className = 'px-2.5 py-0.5 text-xs font-bold rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200';
  } else {
    badge.textContent = 'Awaiting Review';
    badge.className = 'px-2.5 py-0.5 text-xs font-bold rounded-full bg-amber-50 text-amber-700 border border-amber-200';
  }

  updateSevenStagePipeline(job);

  const logsContainer = document.getElementById('jobLogsList');
  logsContainer.innerHTML = (job.logs || []).map((l) => `<div>${escapeHtml(l)}</div>`).join('');
  logsContainer.scrollTop = logsContainer.scrollHeight;

  const errorBanner = document.getElementById('globalErrorBanner');
  if (job.error) {
    showError(job.error);
  } else {
    errorBanner.classList.add('hidden');
  }

  const isBusy = job.status === 'processing' || state.inFlightAction;
  const btnTranscribe = document.getElementById('btnStartTranscribe');
  const btnTranslate = document.getElementById('btnTranslateSelected');
  const btnLipSync = document.getElementById('btnGenerateLipSync');
  const btnGenSpeech = document.getElementById('btnGenerateSpeech');
  if (btnTranscribe) btnTranscribe.disabled = isBusy;
  if (btnTranslate) btnTranslate.disabled = isBusy;
  if (btnLipSync) btnLipSync.disabled = isBusy;
  if (btnGenSpeech) {
    btnGenSpeech.disabled = isBusy || !document.getElementById('voiceConsentCheckbox').checked;
  }

  // Step 2: Original Video Preview & 30s Trim Notice
  if (job.video_url) {
    document.getElementById('sectionPreviewAndDetect').classList.remove('hidden');
    const origPlayer = document.getElementById('originalVideoPlayer');
    const targetSrc = job.full_video_url || job.video_url;
    if (!origPlayer.dataset.srcLoaded) {
      origPlayer.src = targetSrc;
      origPlayer.dataset.srcLoaded = 'true';
    }
    if (job.source_duration || job.duration) {
      const fullDur = job.source_duration || job.duration;
      const procDur = job.duration || fullDur;
      document.getElementById('videoDurationBadge').textContent = job.was_trimmed_to_30s
        ? `Full: ${fullDur}s (Dubbing first ${procDur}s)`
        : `${procDur}s`;
    }
    const noticeBanner = document.getElementById('durationNoticeBanner');
    if (job.duration_notice) {
      noticeBanner.textContent = job.duration_notice;
      noticeBanner.classList.remove('hidden');
    } else {
      noticeBanner.classList.add('hidden');
    }
    const refBox = document.getElementById('voiceRefInfoBox');
    if (job.voice_reference && job.voice_reference.notes) {
      refBox.textContent = `Voice Reference: ${job.voice_reference.notes}`;
      refBox.classList.remove('hidden');
    } else {
      refBox.classList.add('hidden');
    }
  }

  // Step 3: Face Check & Speaker Selector (Light Theme Colors)
  if (job.face_check) {
    const fc = job.face_check;
    const box = document.getElementById('faceCheckBox');
    const title = document.getElementById('faceCheckStatusTitle');
    const details = document.getElementById('faceCheckDetails');
    const icon = document.getElementById('faceCheckIcon');

    if (fc.is_valid) {
      box.className = 'p-4 rounded-2xl border border-emerald-200 bg-emerald-50/70 space-y-3';
      title.textContent = fc.verification_status === 'auto_selected_speaker'
        ? 'Active Speaker Auto-Selected'
        : (fc.verification_status === 'user_selected_speaker' ? 'Speaker Track Selected' : 'Speaker Face Verified');
      title.className = 'text-emerald-800 font-bold';
      details.textContent = fc.message;
      details.className = 'text-xs text-emerald-700 mt-1';
      icon.setAttribute('data-lucide', 'check-circle-2');
      icon.className = 'w-5 h-5 text-emerald-600';
    } else if (fc.selection_required) {
      box.className = 'p-4 rounded-2xl border border-amber-200 bg-amber-50/70 space-y-3';
      title.textContent = fc.multiple_active_speakers_warning
        ? 'Multiple Active Speakers Detected — Choose Target Person'
        : 'Select the Person Speaking';
      title.className = 'text-amber-900 font-bold';
      details.textContent = fc.message;
      details.className = 'text-xs text-amber-800 mt-1';
      icon.setAttribute('data-lucide', fc.multiple_active_speakers_warning ? 'alert-triangle' : 'users');
      icon.className = 'w-5 h-5 text-amber-600';
    } else {
      box.className = 'p-4 rounded-2xl border border-rose-200 bg-rose-50/80 space-y-3';
      title.textContent = `Verification Failed: ${fc.error_code}`;
      title.className = 'text-rose-800 font-bold';
      details.textContent = fc.message;
      details.className = 'text-xs text-rose-700 mt-1';
      icon.setAttribute('data-lucide', 'x-circle');
      icon.className = 'w-5 h-5 text-rose-600';
    }

    renderSpeakerSelector(fc);
    lucide.createIcons();
  }

  // Searchable Source Language Selector
  if (job.detected_language && job.face_check && job.face_check.is_valid) {
    document.getElementById('sourceLangBox').classList.remove('hidden');
    document.getElementById('btnStartTranscribe').classList.remove('hidden');

    const sel = document.getElementById('sourceLangSelect');
    if (!sel.dataset.initialized) {
      const candidate = job.source_language || job.detected_language;
      const hasOpt = Array.from(sel.options).some((o) => o.value === candidate);
      const chosen = hasOpt ? candidate : (sel.options[0]?.value || 'en');
      setSourceLanguageValue(chosen);
      sel.dataset.initialized = 'true';
    }
    document.getElementById('detectedLangConfidence').textContent = `(Detected: ${job.detected_language.toUpperCase()})`;

    const confWarnEl = document.getElementById('langConfidenceWarning');
    if (confWarnEl) {
      const conf = job.detected_language_confidence ?? 1.0;
      if (conf < 0.70) {
        confWarnEl.textContent =
          `Low detection confidence (${Math.round(conf * 100)}%). Verify or pick the correct source language below before transcribing.`;
        confWarnEl.classList.remove('hidden');
      } else {
        confWarnEl.classList.add('hidden');
      }
    }
  }

  // Step 4: Transcript Editor
  if (job.transcript) {
    document.getElementById('sectionTranscript').classList.remove('hidden');
    document.getElementById('transcriptLangTag').textContent = `${getFlag(job.transcript.language)} Source: ${job.transcript.language.toUpperCase()}`;
    const ta = document.getElementById('sourceTranscriptInput');
    if (!ta.dataset.loaded || job.current_step <= 4) {
      ta.value = job.transcript.text;
      ta.dataset.loaded = 'true';
    }
  }

  // Step 5 & 6: Targets & Translations
  if (job.current_step >= 5 || Object.keys(job.translations || {}).length > 0) {
    document.getElementById('sectionTargetsAndTranslations').classList.remove('hidden');
    if ((job.selected_targets || []).length > 0 && state.selectedTargets.size === 0) {
      job.selected_targets.forEach((c) => state.selectedTargets.add(c));
      syncTargetSelectionUI();
    }
  }

  if (job.translations && Object.keys(job.translations).length > 0) {
    document.getElementById('translationsEditorContainer').classList.remove('hidden');
    document.getElementById('sectionVoiceAndAudio').classList.remove('hidden');
    renderTranslationCards(job.translations);
    renderVoiceCloningReadiness(job.voice_cloning_availability || {});
  }

  // Step 8: Audio Previews
  if (job.generated_audio && Object.keys(job.generated_audio).length > 0) {
    document.getElementById('audioPreviewContainer').classList.remove('hidden');
    renderAudioPreviewCards(job.generated_audio);
  } else {
    state.lastAudioHash = null;
    document.getElementById('audioPreviewContainer').classList.add('hidden');
  }

  // Step 9 & 10: Final Comparison & Exports
  if (job.final_videos && Object.keys(job.final_videos).length > 0) {
    document.getElementById('sectionFinalComparison').classList.remove('hidden');
    renderFinalComparisons(job);
  } else {
    state.lastComparisonHash = null;
    document.getElementById('sectionFinalComparison').classList.add('hidden');
  }
}

// ============================================================================
// SEARCHABLE LANGUAGE DROPDOWNS & FLAGS
// ============================================================================
function populateSourceLanguageDropdown() {
  const select = document.getElementById('sourceLangSelect');
  if (!select) return;
  select.innerHTML = state.languages
    .map((lang) => `<option value="${lang.code}">${lang.name} (${lang.native_name}) [${lang.code}]</option>`)
    .join('');
  filterSourceLangOptions();
  if (state.languages.length > 0) {
    setSourceLanguageValue(select.value || state.languages[0].code);
  }
}

window.toggleSourceLangDropdown = function () {
  const dd = document.getElementById('sourceLangDropdown');
  if (!dd) return;
  dd.classList.toggle('hidden');
  if (!dd.classList.contains('hidden')) {
    const inp = document.getElementById('sourceLangSearch');
    if (inp) {
      inp.value = '';
      filterSourceLangOptions();
      inp.focus();
    }
  }
};

window.filterSourceLangOptions = function () {
  const listEl = document.getElementById('sourceLangDropdownList');
  const query = (document.getElementById('sourceLangSearch')?.value || '').trim().toLowerCase();
  const currentVal = document.getElementById('sourceLangSelect')?.value;
  if (!listEl) return;

  const matches = state.languages.filter(
    (l) => !query || l.name.toLowerCase().includes(query) || l.native_name.toLowerCase().includes(query) || l.code.toLowerCase().includes(query)
  );

  if (matches.length === 0) {
    listEl.innerHTML = `<div class="p-2 text-xs text-[#77778A] text-center">No matching languages</div>`;
    return;
  }

  listEl.innerHTML = matches
    .map((lang) => {
      const active = lang.code === currentVal;
      return `
        <button type="button" onclick="selectSourceLanguageOption('${lang.code}')" class="w-full px-2.5 py-2 rounded-lg text-left text-xs flex items-center justify-between transition ${
          active ? 'bg-[#F2EEFF] text-[#7047EB] font-bold' : 'text-[#17172B] hover:bg-[#FAFAFC]'
        }">
          <span>${getFlag(lang.code)} ${escapeHtml(lang.name)} <span class="text-[#77778A] font-normal">(${escapeHtml(lang.native_name)})</span></span>
          <span class="text-[10px] font-mono uppercase text-[#77778A]">${escapeHtml(lang.code)}</span>
        </button>
      `;
    })
    .join('');
};

window.selectSourceLanguageOption = function (code) {
  setSourceLanguageValue(code);
  document.getElementById('sourceLangDropdown')?.classList.add('hidden');
};

function setSourceLanguageValue(code) {
  const select = document.getElementById('sourceLangSelect');
  const label = document.getElementById('sourceLangTriggerLabel');
  if (select) select.value = code;
  const info = state.languages.find((l) => l.code === code);
  if (label && info) {
    label.textContent = `${getFlag(info.code)} ${info.name} (${info.native_name}) [${info.code.toUpperCase()}]`;
  } else if (label) {
    label.textContent = code.toUpperCase();
  }
  filterSourceLangOptions();
}

function renderTargetLanguageGrid() {
  const grid = document.getElementById('targetLanguagesGrid');
  if (!grid) return;
  const q = (document.getElementById('targetLangSearch')?.value || '').trim().toLowerCase();
  grid.innerHTML = '';

  const filtered = state.languages.filter(
    (l) => !q || l.name.toLowerCase().includes(q) || l.native_name.toLowerCase().includes(q) || l.code.toLowerCase().includes(q)
  );

  filtered.forEach((lang) => {
    const isSel = state.selectedTargets.has(lang.code);
    const card = document.createElement('div');
    card.className = `lang-card ${isSel ? 'selected' : ''} cursor-pointer rounded-2xl p-3 flex flex-col justify-between gap-2`;
    card.dataset.code = lang.code;

    const badge = lang.voice_cloning_supported
      ? `<span class="text-[10px] px-2 py-0.5 rounded-full font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">Cloning Ready</span>`
      : `<span class="text-[10px] px-2 py-0.5 rounded-full font-semibold bg-amber-50 text-amber-700 border border-amber-200">Synthetic Only</span>`;

    card.innerHTML = `
      <div class="flex items-start justify-between gap-1">
        <div>
          <div class="text-xs font-bold text-[#17172B]">${getFlag(lang.code)} ${escapeHtml(lang.name)}</div>
          <div class="text-[11px] text-[#77778A]">${escapeHtml(lang.native_name)}</div>
        </div>
        <span class="text-[10px] font-mono text-[#77778A] uppercase">${escapeHtml(lang.code)}</span>
      </div>
      <div>${badge}</div>
    `;

    card.addEventListener('click', () => {
      if (state.selectedTargets.has(lang.code)) {
        state.selectedTargets.delete(lang.code);
      } else {
        state.selectedTargets.add(lang.code);
      }
      syncTargetSelectionUI();
    });

    grid.appendChild(card);
  });

  syncTargetSelectionUI();
}

window.filterTargetLanguageGrid = function () {
  renderTargetLanguageGrid();
};

window.clearSelectedTargets = function () {
  state.selectedTargets.clear();
  syncTargetSelectionUI();
};

window.removeSelectedTarget = function (code) {
  state.selectedTargets.delete(code);
  syncTargetSelectionUI();
};

function syncTargetSelectionUI() {
  document.getElementById('selectedTargetCount').textContent = state.selectedTargets.size;
  document.querySelectorAll('#targetLanguagesGrid .lang-card').forEach((card) => {
    card.classList.toggle('selected', state.selectedTargets.has(card.dataset.code));
  });

  const bar = document.getElementById('selectedTargetsBar');
  const chips = document.getElementById('selectedTargetsChips');
  if (!bar || !chips) return;
  if (state.selectedTargets.size === 0) {
    bar.classList.add('hidden');
    chips.innerHTML = '';
    return;
  }

  bar.classList.remove('hidden');
  chips.innerHTML = Array.from(state.selectedTargets)
    .map((code) => {
      const info = state.languages.find((l) => l.code === code) || { name: code, code };
      return `
        <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white border border-[#7047EB]/30 text-xs font-semibold text-[#17172B] shadow-sm">
          <span>${getFlag(code)} ${escapeHtml(info.name)}</span>
          <button type="button" onclick="removeSelectedTarget('${escapeHtml(code)}')" class="text-[#77778A] hover:text-rose-600 font-bold" aria-label="Remove ${escapeHtml(info.name)}">&times;</button>
        </span>
      `;
    })
    .join('');
}

// ============================================================================
// PIPELINE STEP ACTIONS (With In-Flight Double-Click Protection)
// ============================================================================
async function startTranscription() {
  if (state.inFlightAction) return;
  state.inFlightAction = true;
  document.getElementById('btnStartTranscribe').disabled = true;

  const srcLang = document.getElementById('sourceLangSelect').value;
  const formData = new FormData();
  formData.append('source_language', srcLang);
  delete document.getElementById('sourceTranscriptInput').dataset.loaded;

  try {
    await fetch(`${API_BASE}/jobs/${state.jobId}/transcribe`, { method: 'POST', body: formData });
    startPolling();
  } catch (err) {
    state.inFlightAction = false;
    showError(err.message);
  }
}

async function saveTranscriptAndContinue() {
  const updatedText = document.getElementById('sourceTranscriptInput').value;
  const srcLang = document.getElementById('sourceLangSelect').value;

  await fetch(`${API_BASE}/jobs/${state.jobId}/transcript`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: updatedText, language: srcLang }),
  });

  document.getElementById('sectionTargetsAndTranslations').classList.remove('hidden');
  document.getElementById('sectionTargetsAndTranslations').scrollIntoView({ behavior: 'smooth' });
  if (window.MultiDubMotion) window.MultiDubMotion.showToast('Transcript saved.', 'success');
}

async function triggerTranslations() {
  if (state.inFlightAction) return;
  const targets = Array.from(state.selectedTargets);
  if (targets.length === 0) {
    if (window.MultiDubMotion) window.MultiDubMotion.showToast('Please select at least one target language.', 'warning');
    return;
  }

  state.inFlightAction = true;
  document.getElementById('btnTranslateSelected').disabled = true;

  try {
    const updatedText = document.getElementById('sourceTranscriptInput').value;
    const srcLang = document.getElementById('sourceLangSelect').value;
    await fetch(`${API_BASE}/jobs/${state.jobId}/transcript`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: updatedText, language: srcLang }),
    });

    state.lastTranslationHash = null;
    await fetch(`${API_BASE}/jobs/${state.jobId}/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_languages: targets }),
    });
    startPolling();
  } catch (err) {
    state.inFlightAction = false;
    showError(err.message);
  }
}

function renderTranslationCards(translations) {
  const keys = Object.keys(translations).sort().join(',');
  if (state.lastTranslationHash === keys) return;
  state.lastTranslationHash = keys;

  const container = document.getElementById('translationCardsList');
  container.innerHTML = '';

  Object.entries(translations).forEach(([code, item]) => {
    const langInfo = state.languages.find((l) => l.code === code) || { name: code, voice_cloning_supported: false };
    const warning = !langInfo.voice_cloning_supported
      ? `<div class="mt-2 p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-[11px] text-amber-800">
           <strong>Fallback Notice:</strong> Voice cloning unavailable for ${escapeHtml(langInfo.name)}. Standard synthetic voice (${escapeHtml(langInfo.synthetic_fallback_label)}) will be offered.
         </div>`
      : '';

    const card = document.createElement('div');
    card.className = 'p-4 rounded-2xl bg-[#FAFAFC] border border-[#E8E8EF] space-y-2.5';
    card.innerHTML = `
      <div class="flex items-center justify-between">
        <span class="text-xs font-bold text-[#17172B]">${getFlag(code)} ${escapeHtml(langInfo.name)} (${escapeHtml(code.toUpperCase())})</span>
        <button type="button" onclick="saveSingleTranslation('${escapeHtml(code)}')" class="text-[11px] px-3 py-1 rounded-lg btn-secondary-light font-semibold">
          Save Edit
        </button>
      </div>
      <textarea id="trans-input-${escapeHtml(code)}" rows="3" class="w-full bg-white border border-[#E8E8EF] rounded-xl p-3 text-xs text-[#17172B] focus:border-[#7047EB] outline-none">${escapeHtml(item.text)}</textarea>
      ${warning}
    `;
    container.appendChild(card);
  });
}

window.saveSingleTranslation = async function (langCode) {
  const val = document.getElementById(`trans-input-${langCode}`).value;
  await fetch(`${API_BASE}/jobs/${state.jobId}/translations`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target_lang: langCode, text: val }),
  });
  if (window.MultiDubMotion) window.MultiDubMotion.showToast(`Saved ${langCode.toUpperCase()} edit.`, 'success');
};

function renderVoiceCloningReadiness(availMap) {
  const box = document.getElementById('voiceAvailabilityBox');
  const list = document.getElementById('voiceAvailabilityList');
  const fallbackBox = document.getElementById('syntheticFallbackChoiceBox');
  const entries = Object.values(availMap || {});
  if (entries.length === 0) {
    box.classList.add('hidden');
    fallbackBox.classList.add('hidden');
    return;
  }

  box.classList.remove('hidden');
  let anyNeedsFallback = false;
  list.innerHTML = entries
    .map((item) => {
      if (item.can_clone_now) {
        return `<div class="flex items-start gap-2 text-emerald-700 font-medium">
          <span class="font-bold uppercase">${getFlag(item.target_lang)} ${escapeHtml(item.target_lang)}:</span>
          <span>✓ Voice Cloning Ready (${escapeHtml(item.active_engine || 'Configured')})</span>
        </div>`;
      }
      anyNeedsFallback = true;
      return `<div class="flex items-start gap-2 text-amber-800 font-medium">
        <span class="font-bold uppercase">${getFlag(item.target_lang)} ${escapeHtml(item.target_lang)}:</span>
        <span>⚠ Voice preservation unavailable — ${escapeHtml(item.reason)}</span>
      </div>`;
    })
    .join('');

  fallbackBox.classList.toggle('hidden', !anyNeedsFallback);
}

async function triggerSpeechGeneration() {
  if (state.inFlightAction) return;
  state.inFlightAction = true;
  document.getElementById('btnGenerateSpeech').disabled = true;

  try {
    const textareas = document.querySelectorAll('[id^="trans-input-"]');
    for (const ta of textareas) {
      const code = ta.id.replace('trans-input-', '');
      await fetch(`${API_BASE}/jobs/${state.jobId}/translations`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_lang: code, text: ta.value }),
      });
    }

    const consent = document.getElementById('voiceConsentCheckbox').checked;
    const allowFallback = document.getElementById('allowSyntheticFallbackCheckbox').checked;
    state.lastAudioHash = null;
    state.lastComparisonHash = null;

    await fetch(`${API_BASE}/jobs/${state.jobId}/generate-speech`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        consent_granted: consent,
        allow_synthetic_fallback: allowFallback,
      }),
    });
    startPolling();
  } catch (err) {
    state.inFlightAction = false;
    showError(err.message);
  }
}

function renderAudioPreviewCards(audioMap) {
  const keys = Object.keys(audioMap).sort().join(',') + ':' + Object.values(audioMap).map((a) => a.duration).join(',');
  if (state.lastAudioHash === keys) return;
  state.lastAudioHash = keys;

  const container = document.getElementById('audioPreviewCards');
  container.innerHTML = '';

  Object.entries(audioMap).forEach(([code, info]) => {
    const langInfo = state.languages.find((l) => l.code === code) || { name: code };
    const isCloned = info.voice_type === 'cloned';

    const card = document.createElement('div');
    card.className = 'p-4 rounded-2xl bg-[#FAFAFC] border border-[#E8E8EF] space-y-3';
    card.innerHTML = `
      <div class="flex items-center justify-between gap-2">
        <div>
          <h4 class="text-xs font-bold text-[#17172B]">${getFlag(code)} ${escapeHtml(langInfo.name)} (${escapeHtml(code.toUpperCase())})</h4>
          <span class="text-[11px] text-[#77778A]">${escapeHtml(info.engine)} &bull; ${info.duration}s</span>
        </div>
        <span class="text-[10px] px-2.5 py-0.5 rounded-full font-bold border ${
          isCloned ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-700 border-amber-200'
        }">
          ${isCloned ? 'Cloned Voice' : 'Standard Synthetic Fallback'}
        </span>
      </div>
      <audio controls class="w-full h-9" src="${info.audio_url}?t=${Date.now()}"></audio>
      <p class="text-[11px] leading-snug ${isCloned ? 'text-emerald-700' : 'text-amber-800'}">${escapeHtml(info.notice)}</p>
    `;
    container.appendChild(card);
  });
}

async function triggerLipSync() {
  if (state.inFlightAction) return;
  state.inFlightAction = true;
  document.getElementById('btnGenerateLipSync').disabled = true;
  state.lastComparisonHash = null;

  try {
    await fetch(`${API_BASE}/jobs/${state.jobId}/lip-sync`, { method: 'POST' });
    startPolling();
  } catch (err) {
    state.inFlightAction = false;
    showError(err.message);
  }
}

// ============================================================================
// SPEAKER SELECTION OVERLAY (Light Theme)
// ============================================================================
function renderSpeakerSelector(fc) {
  const container = document.getElementById('speakerSelectionContainer');
  const candidates = fc.face_candidates || [];
  if (!container) return;

  const showSelector = fc.selection_required || (candidates.length > 1 && fc.preview_image_url);
  if (!showSelector || !fc.preview_image_url || candidates.length === 0) {
    container.classList.add('hidden');
    return;
  }

  container.classList.remove('hidden');
  const promptEl = document.getElementById('speakerSelectionPrompt');
  const voiceTag = document.getElementById('speakerAudioVoicesTag');
  if (fc.selection_required) {
    promptEl.textContent = fc.multiple_active_speakers_warning
      ? 'Multiple active speakers heard — click a person marker to choose who to dub:'
      : 'Click on the person speaking to continue:';
    promptEl.className = 'text-xs font-bold text-amber-800';
  } else {
    promptEl.textContent = 'Active speaker selected (click another marker to switch target face):';
    promptEl.className = 'text-xs font-bold text-emerald-700';
  }
  voiceTag.textContent = `Audio voices ~${fc.estimated_audio_voices || 1} | Static ignored: ${fc.static_objects_ignored || 0}`;

  const selHash = `${fc.preview_image_url}|${fc.selected_track_id}|${candidates.length}|${fc.selection_required}`;
  if (container.dataset.hash === selHash) return;
  container.dataset.hash = selHash;

  const img = document.getElementById('facePreviewImg');
  if (!img.dataset.loadedUrl || img.dataset.loadedUrl !== fc.preview_image_url) {
    img.src = `${fc.preview_image_url}?t=${Date.now()}`;
    img.dataset.loadedUrl = fc.preview_image_url;
  }

  const overlay = document.getElementById('faceMarkersOverlay');
  const btnWrap = document.getElementById('speakerCandidateButtons');
  overlay.innerHTML = '';
  btnWrap.innerHTML = '';

  candidates.forEach((cand, idx) => {
    const isSel = fc.selected_track_id !== null && fc.selected_track_id === cand.track_id;
    const [nx, ny, nw, nh] = cand.norm_bbox || [0.2, 0.2, 0.2, 0.2];

    const marker = document.createElement('button');
    marker.type = 'button';
    marker.title = `Select ${cand.label}`;
    marker.style.left = `${(nx * 100).toFixed(2)}%`;
    marker.style.top = `${(ny * 100).toFixed(2)}%`;
    marker.style.width = `${(nw * 100).toFixed(2)}%`;
    marker.style.height = `${(nh * 100).toFixed(2)}%`;
    marker.className = `absolute rounded-md border-2 transition cursor-pointer group ${
      isSel
        ? 'border-emerald-400 bg-emerald-400/15 shadow-[0_0_0_2px_rgba(16,185,129,0.4)]'
        : 'border-amber-400 hover:border-[#7047EB] bg-amber-400/10 hover:bg-[#7047EB]/15'
    }`;

    const badge = document.createElement('span');
    badge.className = `absolute -top-6 left-0 px-1.5 py-0.5 rounded text-[10px] font-bold whitespace-nowrap shadow-sm ${
      isSel ? 'bg-emerald-500 text-white' : 'bg-amber-400 text-[#17172B] group-hover:bg-[#7047EB] group-hover:text-white'
    }`;
    badge.textContent = isSel ? `✓ ${cand.label}` : `${idx + 1}. ${cand.label}`;
    marker.appendChild(badge);
    marker.onclick = () => selectSpeakerCandidate(cand.track_id);
    overlay.appendChild(marker);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `px-3 py-1.5 rounded-xl text-xs font-semibold border transition ${
      isSel
        ? 'bg-emerald-50 border-emerald-300 text-emerald-800'
        : 'bg-white hover:bg-[#F2EEFF] border-[#E8E8EF] text-[#17172B] hover:border-[#7047EB]'
    }`;
    const activityTxt = cand.mouth_motion_score > 0.02 ? 'speaking cues' : 'minimal mouth motion';
    btn.textContent = `${isSel ? '✓ ' : ''}${cand.label} (${activityTxt})`;
    btn.onclick = () => selectSpeakerCandidate(cand.track_id);
    btnWrap.appendChild(btn);
  });
}

async function selectSpeakerCandidate(trackId) {
  if (!state.jobId) return;
  await fetch(`${API_BASE}/jobs/${state.jobId}/select-speaker`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ track_id: trackId }),
  });
  await pollJobStatus();
}

// ============================================================================
// VIDEO PREVIEW, COMPARISON & RELIABLE MP4 DOWNLOAD
// ============================================================================
function renderFinalComparisons(job) {
  const videos = job.final_videos;
  const langs = Object.keys(videos);
  const hash = langs.join(',') + ':' + langs.map((l) => videos[l].duration).join(',');
  if (state.lastComparisonHash === hash) return;
  state.lastComparisonHash = hash;

  const tabsContainer = document.getElementById('comparisonTabs');
  tabsContainer.innerHTML = '';

  langs.forEach((lang, idx) => {
    const langInfo = state.languages.find((l) => l.code === lang) || { name: lang };
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `px-3.5 py-1.5 rounded-xl text-xs font-bold transition ${
      idx === 0 ? 'btn-gradient' : 'btn-secondary-light'
    }`;
    btn.textContent = `${getFlag(lang)} ${langInfo.name} (${lang.toUpperCase()})`;
    btn.onclick = () => selectComparisonLanguage(job, lang, btn);
    tabsContainer.appendChild(btn);
  });

  const exportsGrid = document.getElementById('allExportsGrid');
  exportsGrid.innerHTML = '';
  langs.forEach((lang) => {
    const v = videos[lang];
    const langInfo = state.languages.find((l) => l.code === lang) || { name: lang };
    const item = document.createElement('div');
    item.className = 'p-3.5 rounded-2xl bg-[#FAFAFC] border border-[#E8E8EF] flex items-center justify-between gap-2';
    item.innerHTML = `
      <div class="min-w-0">
        <div class="text-xs font-bold text-[#17172B] truncate">${getFlag(lang)} ${escapeHtml(langInfo.name)} (${escapeHtml(lang.toUpperCase())})</div>
        <div class="text-[10px] text-[#77778A] truncate">${escapeHtml(v.lip_sync_engine)} &bull; ${v.duration}s</div>
      </div>
      <button type="button" onclick="downloadDubbedMp4('${escapeHtml(lang)}', '${escapeHtml(v.video_url)}')" class="px-3 py-1.5 rounded-xl text-xs font-bold btn-gradient flex items-center gap-1 shrink-0">
        <i data-lucide="download" class="w-3.5 h-3.5"></i> MP4
      </button>
    `;
    exportsGrid.appendChild(item);
  });

  if (langs.length > 0) {
    selectComparisonLanguage(job, langs[0], tabsContainer.firstChild);
  }
  lucide.createIcons();
}

function selectComparisonLanguage(job, lang, activeBtn) {
  state.activeComparisonLang = lang;

  const tabs = document.getElementById('comparisonTabs').children;
  for (const t of tabs) t.className = 'px-3.5 py-1.5 rounded-xl text-xs font-bold btn-secondary-light transition';
  if (activeBtn) activeBtn.className = 'px-3.5 py-1.5 rounded-xl text-xs font-bold btn-gradient transition';

  const origPlayer = document.getElementById('compOriginalVideo');
  const dubPlayer = document.getElementById('compDubbedVideo');
  const dubData = job.final_videos[lang];
  const langInfo = state.languages.find((l) => l.code === lang) || { name: lang };

  // Inline streaming URLs (no download=1 so HTTP byte range streaming never clashes with download attachments)
  origPlayer.src = job.video_url;
  dubPlayer.src = `${dubData.video_url}?t=${Date.now()}`;

  document.getElementById('compOrigLang').textContent = `Source: ${(job.source_language || 'auto').toUpperCase()}`;
  document.getElementById('compDubbedBadge').textContent = `${langInfo.name} (${dubData.voice_type === 'cloned' ? 'Cloned' : 'Synthetic'})`;
  document.getElementById('compEngineNote').textContent = dubData.lip_sync_engine;

  const detailsList = document.getElementById('compVideoDetailsList');
  if (detailsList) {
    const faceLabel = job.face_check?.selected_track_id !== null && job.face_check?.selected_track_id !== undefined
      ? `Track #${job.face_check.selected_track_id}`
      : 'Single Speaker';
    detailsList.innerHTML = `
      <dt class="text-[#77778A]">Source File</dt><dd class="font-semibold text-[#17172B] truncate">${escapeHtml(job.video_filename || 'video.mp4')}</dd>
      <dt class="text-[#77778A]">Output Duration</dt><dd class="font-semibold text-[#17172B]">${dubData.duration}s ${job.was_trimmed_to_30s ? `(from ${job.source_duration}s)` : ''}</dd>
      <dt class="text-[#77778A]">Voice Preservation</dt><dd class="font-semibold ${dubData.voice_preserved ? 'text-emerald-700' : 'text-amber-700'}">${dubData.voice_preserved ? 'Cloned Speaker Voice' : 'Standard Synthetic'}</dd>
      <dt class="text-[#77778A]">Locked Face Track</dt><dd class="font-semibold text-[#17172B]">${escapeHtml(faceLabel)}</dd>
    `;
  }
}

window.downloadActiveDubbedVideo = function () {
  if (!state.currentJob || !state.activeComparisonLang) return;
  const dubData = state.currentJob.final_videos?.[state.activeComparisonLang];
  if (!dubData) return;
  downloadDubbedMp4(state.activeComparisonLang, dubData.video_url);
};

window.downloadDubbedMp4 = async function (lang, baseVideoUrl) {
  const cleanBase = baseVideoUrl.split('?')[0];
  const dlUrl = `${cleanBase}?download=1`;
  try {
    const res = await fetch(dlUrl, { method: 'GET' });
    if (!res.ok) {
      let msg = `Download failed (HTTP ${res.status})`;
      try {
        const err = await res.json();
        if (err.detail) msg = err.detail;
      } catch (_) {}
      throw new Error(msg);
    }
    const blob = await res.blob();
    if (!blob || blob.size === 0) {
      throw new Error('Generated MP4 file was empty.');
    }
    const cd = res.headers.get('content-disposition') || '';
    const m = cd.match(/filename="?([^";]+)"?/i);
    const filename = m && m[1] ? m[1] : `multidub_${lang}.mp4`;

    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 4000);
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(`Downloaded ${filename}`, 'success');
  } catch (err) {
    showError(`MP4 Download Error: ${err.message}`);
    if (window.MultiDubMotion) window.MultiDubMotion.showToast(`Download error: ${err.message}`, 'error');
  }
};

// ============================================================================
// REGISTRY MODAL & UTILITIES
// ============================================================================
function renderRegistryModalTable() {
  const tbody = document.getElementById('registryTableBody');
  if (!tbody) return;
  tbody.innerHTML = state.languages
    .map(
      (lang) => `
      <tr class="hover:bg-[#FAFAFC]">
        <td class="py-2.5 px-3 font-bold text-[#17172B]">${getFlag(lang.code)} ${escapeHtml(lang.name)} <span class="text-[#77778A] font-normal">(${escapeHtml(lang.code)})</span></td>
        <td class="py-2.5 px-3 text-emerald-700 font-medium">${lang.asr_supported ? '✓ ASR Ready' : '✗'}</td>
        <td class="py-2.5 px-3 text-emerald-700 font-medium">${lang.translation_supported ? '✓ MT Ready' : '✗'}</td>
        <td class="py-2.5 px-3 font-semibold ${lang.voice_cloning_supported ? 'text-emerald-700' : 'text-amber-700'}">
          ${lang.voice_cloning_supported ? '✓ Supported' : '✗ Fallback Only'}
        </td>
        <td class="py-2.5 px-3 text-[#77778A]">${escapeHtml(lang.synthetic_fallback_label)}</td>
        <td class="py-2.5 px-3 text-emerald-700 font-medium">${lang.lipsync_supported ? '✓ Supported' : '✗'}</td>
        <td class="py-2.5 px-3 text-[#77778A] max-w-xs">${escapeHtml(lang.notes)}</td>
      </tr>`
    )
    .join('');
}

async function discardCurrentJob() {
  if (!state.jobId) return;
  if (!confirm('Are you sure you want to permanently delete this job and all uploaded media from the server?')) return;

  await fetch(`${API_BASE}/jobs/${state.jobId}`, { method: 'DELETE' });
  if (window.MultiDubMotion) window.MultiDubMotion.showToast('Job media permanently deleted.', 'info');
  resetStudioSession();
}

function showLoadingBanner(msg) {
  document.getElementById('pipelineProgressCard').classList.remove('hidden');
  document.getElementById('stepTitle').textContent = msg;
}

function showError(msg) {
  const banner = document.getElementById('globalErrorBanner');
  banner.classList.remove('hidden');
  document.getElementById('globalErrorMessage').textContent = msg;
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text == null ? '' : String(text);
  return div.innerHTML;
}
