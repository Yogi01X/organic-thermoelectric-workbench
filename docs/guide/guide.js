(() => {
  const data = JSON.parse(document.getElementById('guide-data').textContent);
  const scenes = data.scenes;
  const staticMode = data.mode === 'static';
  const tour = document.getElementById('tour');
  const playButton = document.getElementById('tour-play');
  const previousButton = document.getElementById('tour-previous');
  const nextButton = document.getElementById('tour-next');
  const chapterButtons = [...document.querySelectorAll('.chapter')];
  const frame = document.getElementById('scene-frame');
  const image = document.getElementById('scene-image');
  const imageLink = document.getElementById('scene-image-link');
  const caption = document.getElementById('scene-caption');
  const cursor = document.getElementById('guide-cursor');
  const highlight = document.getElementById('scene-highlight');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let index = 0;
  let playing = false;
  let completed = false;
  let epoch = 0;
  let cursorAnimation = null;
  const preloaded = new Map();
  const explorerFrame = document.getElementById('data-explorer-frame');
  const benchmarkFrame = document.getElementById('benchmark-frame');
  const replayMap = document.getElementById('replay-map');
  const evidenceMap = document.querySelector('.evidence-map');
  const fullscreenButton = document.getElementById('fullscreen-map');

  if (fullscreenButton && document.fullscreenEnabled) {
    const mapSection = fullscreenButton.closest('.mindmap-section');
    const status = document.getElementById('fullscreen-map-status');
    fullscreenButton.hidden = false;
    document.addEventListener('fullscreenchange', () => {
      fullscreenButton.textContent = document.fullscreenElement === mapSection ? 'Exit full screen' : 'Full screen';
      status.textContent = '';
    });
    fullscreenButton.addEventListener('click', async () => {
      try {
        if (document.fullscreenElement === mapSection) {
          await document.exitFullscreen();
        } else {
          await mapSection.requestFullscreen();
        }
      } catch {
        status.textContent = 'Full screen is unavailable. Open the combined SVG to zoom in.';
      }
    });
    const exploreLink = mapSection.querySelector('.map-outcome a');
    exploreLink?.addEventListener('click', async (event) => {
      if (document.fullscreenElement !== mapSection) return;
      event.preventDefault();
      try {
        await document.exitFullscreen();
        window.location.hash = exploreLink.hash;
      } catch {
        status.textContent = 'Exit full screen before opening the database.';
      }
    });
  }

  if (replayMap && evidenceMap) {
    const syncMapMotion = () => {
      replayMap.hidden = reducedMotion.matches;
      if (reducedMotion.matches) evidenceMap.classList.remove('is-animating');
    };
    syncMapMotion();
    reducedMotion.addEventListener('change', syncMapMotion);
    replayMap.addEventListener('click', () => {
      evidenceMap.classList.remove('is-animating');
      // Flush the reset so a second click can replay the same CSS animation.
      void evidenceMap.offsetWidth;
      evidenceMap.classList.add('is-animating');
    });
  }

  const pfExample = document.getElementById('pf-example');
  if (pfExample) {
    const reported = pfExample.elements.namedItem('reported');
    const outcome = pfExample.querySelector('output');
    const updateOutcome = () => {
      outcome.value = Number(reported.value) === 25
        ? 'Reported and calculated values agree.'
        : 'Reported PF is 1,000× smaller. Check the units and source.';
    };
    reported.addEventListener('change', updateOutcome);
    updateOutcome();
  }

  function fitEmbeddedFrame(embeddedFrame) {
    let observer;
    const connect = () => {
      observer?.disconnect();
      const body = embeddedFrame.contentDocument?.body;
      if (!body || embeddedFrame.contentDocument.URL === 'about:blank') return;
      const fit = () => {
        const height = Math.ceil(body.getBoundingClientRect().height);
        if (height > 0 && Math.abs(embeddedFrame.getBoundingClientRect().height - height) > 1) {
          embeddedFrame.style.height = `${height}px`;
        }
      };
      fit();
      if ('ResizeObserver' in window) {
        observer = new ResizeObserver(fit);
        observer.observe(body);
      }
    };
    embeddedFrame.addEventListener('load', connect);
    connect();
  }

  if (benchmarkFrame) fitEmbeddedFrame(benchmarkFrame);

  function revealExplorerView(view) {
    try {
      const childWindow = explorerFrame.contentWindow;
      const target = explorerFrame.contentDocument?.getElementById(`view-${view}`);
      if (target && explorerFrame.contentDocument.body.classList.contains('all-views')) {
        const top = window.scrollY + explorerFrame.getBoundingClientRect().top + target.getBoundingClientRect().top - childWindow.scrollY - 18;
        window.history.replaceState(null, '', '#data-explorer');
        window.scrollTo({ top: Math.max(0, top), behavior: reducedMotion.matches ? 'auto' : 'smooth' });
        return;
      }
    } catch (_) {
      // Reload the same-origin static frame as a fallback, never another root page.
    }
    const destination = new URL(explorerFrame.src);
    destination.hash = view;
    explorerFrame.src = destination.href;
    document.getElementById('data-explorer').scrollIntoView({ block: 'start', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  }

  if (staticMode && explorerFrame) {
    fitEmbeddedFrame(explorerFrame);
  }

  function assetUrl(filename) {
    return new URL(filename, image.src).href;
  }

  function preload(filename) {
    if (!preloaded.has(filename)) {
      const promise = new Image();
      promise.src = assetUrl(filename);
      preloaded.set(filename, promise.decode ? promise.decode().catch(() => {}) : Promise.resolve());
    }
    return preloaded.get(filename);
  }

  function updatePlayback() {
    const label = completed && !playing ? 'Replay tour' : (playing ? 'Pause tour' : 'Play tour');
    playButton.textContent = label;
    playButton.setAttribute('aria-label', completed && !playing ? 'Replay automatic tour from the first chapter' : (playing ? 'Pause automatic tour' : 'Play automatic tour'));
    document.getElementById('tour-status').textContent = playing ? `Playing · ${index + 1} of ${scenes.length}` : `Paused · ${index + 1} of ${scenes.length}`;
    caption.setAttribute('aria-live', playing ? 'off' : 'polite');
  }

  function pause() {
    playing = false;
    epoch += 1;
    if (cursorAnimation) cursorAnimation.cancel();
    updatePlayback();
  }

  function delay(milliseconds, ticket) {
    return new Promise((resolve) => {
      window.setTimeout(() => resolve(ticket === epoch), milliseconds);
    });
  }

  function placeTarget(target) {
    highlight.style.left = `${target.x - target.width / 2}%`;
    highlight.style.top = `${target.y - target.height / 2}%`;
    highlight.style.width = `${target.width}%`;
    highlight.style.height = `${target.height}%`;
  }

  async function moveCursor(target, ticket) {
    const cursorRect = cursor.getBoundingClientRect();
    const frameRect = frame.getBoundingClientRect();
    const start = cursor.hidden ? {x: 88, y: 88} : {
      x: (cursorRect.left - frameRect.left) / frameRect.width * 100,
      y: (cursorRect.top - frameRect.top) / frameRect.height * 100
    };
    cursor.hidden = false;
    highlight.hidden = false;
    placeTarget(target);
    if (reducedMotion.matches) {
      cursor.style.left = `${target.x}%`;
      cursor.style.top = `${target.y}%`;
      cursor.classList.add('clicked');
      return true;
    }
    cursor.classList.remove('clicked');
    cursorAnimation = cursor.animate([
      {left: `${start.x}%`, top: `${start.y}%`},
      {left: `${target.x}%`, top: `${target.y}%`}
    ], {duration: 700, easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'forwards'});
    try {
      await cursorAnimation.finished;
    } catch (_) {
      return false;
    }
    if (ticket !== epoch) return false;
    cursor.style.left = `${target.x}%`;
    cursor.style.top = `${target.y}%`;
    cursor.classList.add('clicked');
    await delay(380, ticket);
    return ticket === epoch;
  }

  function setSceneImage(filename, altText) {
    const url = assetUrl(filename);
    image.src = url;
    image.alt = altText;
    imageLink.href = url;
  }

  async function swapSceneImage(filename, altText, ticket) {
    await preload(filename);
    if (ticket !== epoch) return false;
    if (!reducedMotion.matches) {
      frame.classList.add('switching');
      if (!await delay(180, ticket)) return false;
    }
    setSceneImage(filename, altText);
    frame.classList.remove('switching');
    return true;
  }

  async function showScene(nextIndex, ticket, animateCursor = true, bringIntoView = true) {
    index = (nextIndex + scenes.length) % scenes.length;
    const scene = scenes[index];
    chapterButtons.forEach((button) => button.setAttribute('aria-current', String(button.dataset.scene === scene.id)));
    document.getElementById('tour-status').textContent = `${playing ? 'Playing' : 'Paused'} · ${index + 1} of ${scenes.length}`;
    if (animateCursor && bringIntoView) {
      frame.scrollIntoView({block: 'center', behavior: reducedMotion.matches ? 'auto' : 'smooth'});
      if (!reducedMotion.matches && !await delay(400, ticket)) return false;
    }
    const openingImage = scene.before_image || scene.image;
    const openingAlt = scene.before_alt || scene.alt;
    if (!await swapSceneImage(openingImage, openingAlt, ticket)) return false;
    frame.setAttribute('aria-label', `${index + 1} of ${scenes.length}: ${scene.title}`);
    document.getElementById('scene-count').textContent = `${String(index + 1).padStart(2, '0')} / ${String(scenes.length).padStart(2, '0')}`;
    document.getElementById('scene-title').textContent = scene.title;
    document.getElementById('scene-description').textContent = scene.description;
    document.getElementById('scene-action').textContent = scene.action;
    const liveLink = document.getElementById('scene-live-link');
    if (staticMode && scene.id === 'source-library' && document.getElementById('function-source')) {
      liveLink.href = '#function-source';
      liveLink.textContent = 'See the registration example above';
      liveLink.onclick = () => {
        document.querySelector('#function-source details').open = true;
      };
      liveLink.classList.remove('local-only');
      liveLink.removeAttribute('aria-label');
    } else if (staticMode && explorerFrame) {
      const explorerView = {
        'source-library': 'explore',
        'polymer-registry': 'materials',
        'structure-registry': 'structures',
        'property-matrix': 'explore'
      }[scene.id] || 'explore';
      liveLink.href = '#data-explorer';
      liveLink.textContent = 'Jump to this function below';
      liveLink.classList.remove('local-only');
      liveLink.setAttribute('aria-label', `Jump to the visible ${scene.title} function on this page`);
      liveLink.onclick = (event) => {
        event.preventDefault();
        revealExplorerView(explorerView);
      };
    } else if (!staticMode) {
      liveLink.onclick = null;
      liveLink.href = scene.live_url;
      liveLink.textContent = `Open live ${scene.title}`;
      liveLink.classList.remove('local-only');
      liveLink.removeAttribute('aria-label');
    }
    if (!animateCursor) {
      cursor.hidden = true;
      highlight.hidden = true;
      return true;
    }
    if (!await moveCursor(scene.target, ticket)) return false;
    if (scene.before_image) {
      if (!await swapSceneImage(scene.image, scene.alt, ticket)) return false;
      document.getElementById('scene-action').textContent = scene.completed_action || scene.action;
    }
    return true;
  }

  function goToScene(nextIndex, focusChapter = false) {
    completed = false;
    pause();
    const ticket = epoch;
    if (focusChapter) chapterButtons[(nextIndex + scenes.length) % scenes.length].focus();
    showScene(nextIndex, ticket, true);
  }

  async function playTour() {
    if (playing) {
      pause();
      return;
    }
    if (reducedMotion.matches) return;
    if (completed) {
      index = 0;
      completed = false;
    }
    playing = true;
    const ticket = ++epoch;
    updatePlayback();
    while (playing && ticket === epoch) {
      if (!await showScene(index, ticket, true, false)) return;
      if (!await delay(3400, ticket)) return;
      if (index === scenes.length - 1) {
        completed = true;
        pause();
        document.getElementById('tour-status').textContent = 'Tour complete · choose a chapter to revisit';
        return;
      }
      index += 1;
    }
  }

  playButton.addEventListener('click', playTour);
  previousButton.addEventListener('click', () => goToScene(index - 1));
  nextButton.addEventListener('click', () => goToScene(index + 1));
  chapterButtons.forEach((button, buttonIndex) => button.addEventListener('click', () => goToScene(buttonIndex)));
  tour.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && playing) {
      event.preventDefault();
      pause();
      return;
    }
    if (event.key === 'ArrowRight') {
      event.preventDefault();
      goToScene(index + 1, true);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      goToScene(index - 1, true);
    }
  });
  tour.addEventListener('focusin', (event) => {
    if (playing && event.target !== playButton) pause();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) pause();
  });
  reducedMotion.addEventListener('change', () => {
    playButton.hidden = reducedMotion.matches;
    if (reducedMotion.matches && playing) pause();
  });
  playButton.hidden = reducedMotion.matches;
  scenes.forEach((scene) => {
    preload(scene.image);
    if (scene.before_image) preload(scene.before_image);
  });
  showScene(0, epoch, false);
  updatePlayback();
  const autoplayPreference = new URLSearchParams(window.location.search).get('autoplay');
  if (autoplayPreference !== '0' && !reducedMotion.matches) {
    playTour();
  }
})();
