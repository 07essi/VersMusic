// Vers Music — Client Application
// Handles Spotify playback state, search, playlists, and synced lyrics.

(function () {
  "use strict";

  // App State
  let state = {
    authenticated: false,
    user: null,
    isPlaying: false,
    currentTrack: null,
    progressMs: 0,
    durationMs: 0,
    lastUpdateTs: 0,
    volume: 70,
    shuffle: false,
    repeat: "off",
    lyrics: [],
    activeLyricIdx: -1,
    currentTab: "home",
    isSeeking: false,
    likedSongIds: new Set(),
    queue: [],
    queueIndex: 0,
  };

  // DOM Elements
  const authModal = document.getElementById("authModal");
  const btnStartLogin = document.getElementById("btnStartLogin");
  const authStatusText = document.getElementById("authStatusText");
  const userAvatar = document.getElementById("userAvatar");
  const userName = document.getElementById("userName");
  const toast = document.getElementById("toast");

  // Navigation
  const navTabs = document.querySelectorAll(".nav-tab");
  const tabViews = document.querySelectorAll(".tab-view");

  // Home
  const homeGreeting = document.getElementById("homeGreeting");
  const homeQuickPicks = document.getElementById("homeQuickPicks");
  const homePlaylists = document.getElementById("homePlaylists");
  const homeRecentTracks = document.getElementById("homeRecentTracks");
  const btnPlayFeatured = document.getElementById("btnPlayFeatured");
  const btnGoExplore = document.getElementById("btnGoExplore");
  const seeAllLiked = document.getElementById("seeAllLiked");

  // Explore
  const exploreSearchInput = document.getElementById("exploreSearchInput");
  const searchClearBtn = document.getElementById("searchClearBtn");
  const searchResultsSection = document.getElementById("searchResultsSection");
  const exploreBrowseSection = document.getElementById("exploreBrowseSection");
  const searchTracksList = document.getElementById("searchTracksList");
  const searchContextsGrid = document.getElementById("searchContextsGrid");
  const genreCards = document.querySelectorAll(".genre-card");

  // Library
  const libLikedHero = document.getElementById("libLikedHero");
  const libLikedCount = document.getElementById("libLikedCount");
  const btnPlayAllLiked = document.getElementById("btnPlayAllLiked");
  const libPlaylistsGrid = document.getElementById("libPlaylistsGrid");

  // Now Playing
  const npLargeCover = document.getElementById("npLargeCover");
  const npBackdropGlow = document.getElementById("npBackdropGlow");
  const npVisualizer = document.getElementById("npVisualizer");
  const npTitle = document.getElementById("npTitle");
  const npArtist = document.getElementById("npArtist");
  const npLikeBtn = document.getElementById("npLikeBtn");
  const npSeekbar = document.getElementById("npSeekbar");
  const npSeekFill = document.getElementById("npSeekFill");
  const npTimeCurrent = document.getElementById("npTimeCurrent");
  const npTimeDuration = document.getElementById("npTimeDuration");
  const npShuffleBtn = document.getElementById("npShuffleBtn");
  const npPrevBtn = document.getElementById("npPrevBtn");
  const npPlayPauseBtn = document.getElementById("npPlayPauseBtn");
  const npPlayIcon = document.getElementById("npPlayIcon");
  const npNextBtn = document.getElementById("npNextBtn");
  const npRepeatBtn = document.getElementById("npRepeatBtn");
  const lyricsBox = document.getElementById("lyricsBox");
  const lyricsBadge = document.getElementById("lyricsBadge");

  // Mini Player
  const miniCover = document.getElementById("miniCover");
  const miniTitle = document.getElementById("miniTitle");
  const miniArtist = document.getElementById("miniArtist");
  const miniLikeBtn = document.getElementById("miniLikeBtn");
  const miniPlayPauseBtn = document.getElementById("miniPlayPauseBtn");
  const miniPlayIcon = document.getElementById("miniPlayIcon");
  const miniPrevBtn = document.getElementById("miniPrevBtn");
  const miniNextBtn = document.getElementById("miniNextBtn");
  const miniShuffleBtn = document.getElementById("miniShuffleBtn");
  const miniRepeatBtn = document.getElementById("miniRepeatBtn");
  const miniSeekbar = document.getElementById("miniSeekbar");
  const miniSeekFill = document.getElementById("miniSeekFill");
  const miniTimeCurrent = document.getElementById("miniTimeCurrent");
  const miniTimeDuration = document.getElementById("miniTimeDuration");
  const miniOpenNp = document.getElementById("miniOpenNp");
  const miniLyricsToggle = document.getElementById("miniLyricsToggle");
  const volumeSlider = document.getElementById("volumeSlider");

  // Utilities
  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add("show");
    setTimeout(() => toast.classList.remove("show"), 2500);
  }

  function formatTime(ms) {
    if (!ms || isNaN(ms)) return "0:00";
    const totalSecs = Math.floor(ms / 1000);
    const mins = Math.floor(totalSecs / 60);
    const secs = totalSecs % 60;
    return `${mins}:${secs < 10 ? "0" : ""}${secs}`;
  }

  function switchTab(tabName) {
    state.currentTab = tabName;
    navTabs.forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.tab === tabName);
    });
    document.querySelectorAll(".dock-tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.tab === tabName);
    });
    tabViews.forEach((view) => {
      view.classList.toggle("active", view.id === `view-${tabName}`);
    });
    // Scroll to top of view
    const mainEl = document.querySelector(".vers-main");
    if (mainEl && tabName !== "nowplaying") mainEl.scrollTop = 0;
  }

  // --- API Handlers ---
  async function fetchStatus() {
    try {
      const res = await fetch("/api/status");
      const data = await res.json();
      if (!data.authenticated) {
        state.authenticated = false;
        authModal.style.display = "flex";
        return;
      }

      authModal.style.display = "none";
      if (!state.authenticated) {
        state.authenticated = true;
        onLoginSuccess(data.user);
      }

      updatePlayerState(data.player);
    } catch (e) {
      console.error("Status fetch error:", e);
    }
  }

  function onLoginSuccess(user) {
    if (user) {
      state.user = user;
      try { localStorage.setItem("vers_user", JSON.stringify(user)); } catch (e) {}
      userName.textContent = user.display_name || "Spotify User";
      if (user.images && user.images.length > 0) {
        userAvatar.src = user.images[0].url;
      }
      const hour = new Date().getHours();
      const greet = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
      homeGreeting.textContent = `${greet}, ${user.display_name?.split(" ")[0] || "Listener"}`;
    }
    loadUserData();
  }

  async function loadUserData() {
    // 1. Liked Tracks
    try {
      const res = await fetch("/api/me/tracks?limit=24");
      if (res.status === 429) {
        if (homeQuickPicks) homeQuickPicks.innerHTML = "<div class='loading-shimmer'>Syncing with Spotify library... (ready in a moment)</div>";
        setTimeout(loadUserData, 10000);
        return;
      }
      const data = await res.json();
      if (data && data.items && data.items.length > 0) {
        state.likedSongIds.clear();
        data.items.forEach((item) => {
          if (item.track) state.likedSongIds.add(item.track.id);
        });
        renderQuickPicks(data.items);
        libLikedCount.textContent = `${data.total || data.items.length} Liked Songs`;
      } else if (homeQuickPicks) {
        homeQuickPicks.innerHTML = "<div style='color:var(--text-3); padding:16px;'>No liked songs found. Search in Explore to play any track!</div>";
      }
    } catch (e) {
      console.error("Error loading liked tracks:", e);
    }

    // 2. Playlists
    try {
      const res = await fetch("/api/me/playlists?limit=20");
      if (res.status === 200) {
        const data = await res.json();
        if (data && data.items) {
          renderPlaylists(data.items);
        }
      }
    } catch (e) {
      console.error("Error loading playlists:", e);
    }

    // 3. Recently Played
    try {
      const res = await fetch("/api/me/recently-played?limit=10");
      if (res.status === 200) {
        const data = await res.json();
        if (data && data.items) {
          renderRecentTracks(data.items);
        }
      }
    } catch (e) {
      console.error("Error loading recently played:", e);
    }
  }

  // --- Rendering Functions ---
  function renderQuickPicks(items) {
    if (!homeQuickPicks) return;
    homeQuickPicks.innerHTML = "";
    const allTracks = items.map((i) => i.track).filter(Boolean);

    allTracks.slice(0, 12).forEach((track, idx) => {
      const card = document.createElement("div");
      card.className = "track-card";
      const coverUrl = track.album?.images?.[1]?.url || track.album?.images?.[0]?.url || "/static/logo.png";
      const artistNames = track.artists?.map((a) => a.name).join(", ") || "Unknown Artist";

      card.innerHTML = `
        <img src="${coverUrl}" alt="${track.name}" loading="lazy" />
        <div class="track-meta">
          <div class="track-title">${track.name}</div>
          <div class="track-artist">${artistNames}</div>
        </div>
        <div class="track-duration">${formatTime(track.duration_ms)}</div>
      `;

      card.addEventListener("click", () => {
        state.queue = allTracks;
        state.queueIndex = idx;
        playTrack(track.uri, track);
      });
      homeQuickPicks.appendChild(card);
    });
  }

  function renderPlaylists(playlists) {
    const containers = [homePlaylists, libPlaylistsGrid];
    containers.forEach((container) => {
      if (!container) return;
      container.innerHTML = "";
      playlists.forEach((pl) => {
        const card = document.createElement("div");
        card.className = "album-card";
        const coverUrl = pl.images?.[0]?.url || "/static/logo.png";

        card.innerHTML = `
          <div class="album-cover-wrap">
            <img src="${coverUrl}" alt="${pl.name}" loading="lazy" />
            <div class="album-play-overlay">
              <svg width="18" height="18"><use href="#i-play"/></svg>
            </div>
          </div>
          <div class="album-title">${pl.name}</div>
          <div class="album-sub">${pl.tracks?.total || 0} tracks</div>
        `;

        card.addEventListener("click", () => playContext(pl.uri));
        container.appendChild(card);
      });
    });
  }

  function renderRecentTracks(items) {
    if (!homeRecentTracks) return;
    homeRecentTracks.innerHTML = "";
    items.forEach((item, idx) => {
      const track = item.track;
      if (!track) return;
      const row = document.createElement("div");
      row.className = "track-row";
      const coverUrl = track.album?.images?.[2]?.url || track.album?.images?.[0]?.url || "/static/logo.png";
      const artistNames = track.artists?.map((a) => a.name).join(", ") || "Unknown Artist";

      row.innerHTML = `
        <span class="track-row-num">${idx + 1}</span>
        <img src="${coverUrl}" alt="${track.name}" loading="lazy" />
        <div class="track-meta">
          <div class="track-title">${track.name}</div>
          <div class="track-artist">${artistNames}</div>
        </div>
        <div class="track-duration">${formatTime(track.duration_ms)}</div>
      `;

      row.addEventListener("click", () => playTrack(track.uri, track));
      homeRecentTracks.appendChild(row);
    });
  }

  // --- Player State Updates ---
  function updatePlayerState(player) {
    if (!player || !player.item) {
      state.isPlaying = false;
      document.body.classList.remove("playing");
      return;
    }

    const item = player.item;
    const isNewTrack = !state.currentTrack || state.currentTrack.id !== item.id;

    state.isPlaying = player.is_playing;
    state.currentTrack = item;
    state.progressMs = player.progress_ms || 0;
    state.durationMs = item.duration_ms || 0;
    state.lastUpdateTs = performance.now();
    state.shuffle = player.shuffle_state || false;
    state.repeat = player.repeat_state || "off";

    if (state.isPlaying) {
      document.body.classList.add("playing");
    } else {
      document.body.classList.remove("playing");
    }

    // Update UI elements
    const title = item.name;
    const artist = item.artists?.map((a) => a.name).join(", ") || "Unknown Artist";
    const coverUrl = item.album?.images?.[0]?.url || "/static/logo.png";
    const isLiked = state.likedSongIds.has(item.id);

    // Now Playing Left
    npTitle.textContent = title;
    npArtist.textContent = artist;
    npLargeCover.src = coverUrl;
    npBackdropGlow.style.backgroundImage = `url('${coverUrl}')`;
    npTimeDuration.textContent = formatTime(state.durationMs);

    // Mini Player
    miniTitle.textContent = title;
    miniArtist.textContent = artist;
    miniCover.src = coverUrl;
    miniTimeDuration.textContent = formatTime(state.durationMs);

    // Icons
    const playIconHref = state.isPlaying ? "#i-pause" : "#i-play";
    npPlayIcon.setAttribute("href", playIconHref);
    miniPlayIcon.setAttribute("href", playIconHref);

    const discordText = document.getElementById("npDiscordText");
    if (discordText) {
      discordText.textContent = state.isPlaying ? "Live on Discord" : "Discord Ready";
    }

    const webAudio = document.getElementById("webAudioPlayer");
    if (webAudio) {
      if (state.isPlaying) {
        if (!webAudio.src || !webAudio.src.includes("/api/player/stream")) {
          webAudio.src = "/api/player/stream";
        }
        webAudio.play().catch(() => {});
      } else {
        webAudio.pause();
      }
    }

    const heartIconHref = isLiked ? "#i-heart-filled" : "#i-heart";
    npLikeBtn.querySelector("use").setAttribute("href", heartIconHref);
    miniLikeBtn.querySelector("use").setAttribute("href", heartIconHref);

    // Shuffle & Repeat buttons
    [npShuffleBtn, miniShuffleBtn].forEach((btn) => btn?.classList.toggle("active", state.shuffle));
    [npRepeatBtn, miniRepeatBtn].forEach((btn) => btn?.classList.toggle("active", state.repeat !== "off"));

    // If new track, load lyrics
    if (isNewTrack) {
      loadLyrics(item.name, item.artists?.[0]?.name || "", Math.round(state.durationMs / 1000));
    }
  }

  // --- Smooth Progress Bar & Lyrics Scroller (60 FPS) ---
  function animationLoop() {
    if (state.isPlaying && !state.isSeeking && state.durationMs > 0) {
      const elapsed = performance.now() - state.lastUpdateTs;
      const currentMs = Math.min(state.progressMs + elapsed, state.durationMs);
      const pct = (currentMs / state.durationMs) * 100;

      // Update seekbars
      npSeekFill.style.width = `${pct}%`;
      miniSeekFill.style.width = `${pct}%`;
      npTimeCurrent.textContent = formatTime(currentMs);
      miniTimeCurrent.textContent = formatTime(currentMs);

      // Update lyrics sync
      if (state.lyrics.length > 0) {
        syncLyricsToTime(currentMs / 1000);
      }
    }
    requestAnimationFrame(animationLoop);
  }

  // --- Lyrics System ---
  async function loadLyrics(track, artist, durationSec) {
    lyricsBox.innerHTML = '<p class="lyrics-placeholder">Fetching live lyrics...</p>';
    state.lyrics = [];
    state.activeLyricIdx = -1;

    try {
      const url = `/api/lyrics?track=${encodeURIComponent(track)}&artist=${encodeURIComponent(artist)}&duration=${durationSec}`;
      const res = await fetch(url);
      const data = await res.json();

      if (data.synced && data.lines && data.lines.length > 0) {
        state.lyrics = data.lines;
        lyricsBadge.textContent = "Synced";
        renderSyncedLyrics(data.lines);
      } else if (data.plain) {
        lyricsBadge.textContent = "Plain";
        lyricsBox.innerHTML = `<div class="plain-lyrics" style="white-space:pre-wrap; line-height:1.7; font-size:16px; color:var(--text-2); padding:10px;">${data.plain}</div>`;
      } else {
        lyricsBadge.textContent = "No Lyrics";
        lyricsBox.innerHTML = '<p class="lyrics-placeholder">No synchronized lyrics found for this song.</p>';
      }
    } catch (e) {
      console.error("Lyrics error:", e);
      lyricsBox.innerHTML = '<p class="lyrics-placeholder">Failed to load lyrics.</p>';
    }
  }

  function renderSyncedLyrics(lines) {
    lyricsBox.innerHTML = "";
    lines.forEach((line, index) => {
      const el = document.createElement("div");
      el.className = "lyrics-line";
      el.id = `lyric-line-${index}`;
      el.textContent = line.text;
      el.addEventListener("click", () => {
        seekToMs(Math.round(line.time * 1000));
      });
      lyricsBox.appendChild(el);
    });
  }

  function syncLyricsToTime(currentSecs) {
    const lines = state.lyrics;
    let targetIdx = -1;

    for (let i = 0; i < lines.length; i++) {
      if (lines[i].time <= currentSecs + 0.15) {
        targetIdx = i;
      } else {
        break;
      }
    }

    if (targetIdx !== state.activeLyricIdx && targetIdx >= 0) {
      // Remove previous active
      if (state.activeLyricIdx >= 0) {
        const prevEl = document.getElementById(`lyric-line-${state.activeLyricIdx}`);
        if (prevEl) prevEl.classList.remove("active");
      }

      state.activeLyricIdx = targetIdx;
      const activeEl = document.getElementById(`lyric-line-${targetIdx}`);
      if (activeEl) {
        activeEl.classList.add("active");
        // Center active lyric in scroll box
        const boxHeight = lyricsBox.clientHeight;
        const lineTop = activeEl.offsetTop - lyricsBox.offsetTop;
        const targetScroll = lineTop - boxHeight / 2 + activeEl.clientHeight / 2;
        lyricsBox.scrollTo({ top: targetScroll, behavior: "smooth" });
      }
    }
  }

  function updatePlayerViewWithTrack(item) {
    if (!item) return;
    const title = item.name;
    const artist = item.artists?.map((a) => a.name).join(", ") || "Unknown Artist";
    const coverUrl = item.album?.images?.[0]?.url || "/static/logo.png";
    const isLiked = state.likedSongIds.has(item.id);

    npTitle.textContent = title;
    npArtist.textContent = artist;
    npLargeCover.src = coverUrl;
    npBackdropGlow.style.backgroundImage = `url('${coverUrl}')`;
    npTimeDuration.textContent = formatTime(item.duration_ms);

    miniTitle.textContent = title;
    miniArtist.textContent = artist;
    miniCover.src = coverUrl;
    miniTimeDuration.textContent = formatTime(item.duration_ms);

    const heartIconHref = isLiked ? "#i-heart-filled" : "#i-heart";
    npLikeBtn.querySelector("use").setAttribute("href", heartIconHref);
    miniLikeBtn.querySelector("use").setAttribute("href", heartIconHref);
  }

  // --- Playback Control Commands ---
  async function playTrack(uri, trackObj) {
    if (trackObj) {
      state.currentTrack = trackObj;
      state.durationMs = trackObj.duration_ms || 180000;
      state.progressMs = 0;
      state.lastUpdateTs = performance.now();
      state.isPlaying = true;
      document.body.classList.add("playing");
      updatePlayerViewWithTrack(trackObj);
      loadLyrics(trackObj.name, trackObj.artists?.[0]?.name || "", Math.round(state.durationMs / 1000));

      const artistName = trackObj.artists?.map((a) => a.name).join(" ") || "";
      const query = `${trackObj.name} ${artistName}`.trim();
      showToast(`Playing ${trackObj.name}...`);

      try {
        await fetch("/api/player/play", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query: query, track: trackObj, uris: [uri] }),
        });
      } catch (e) {
        console.error("Play error:", e);
      }
    }
  }

  async function playContext(contextUri) {
    showToast("Loading playlist tracks...");
    const playlistId = contextUri.split(":").pop();

    try {
      const res = await fetch(`/api/playlist/${playlistId}`);
      if (res.status === 200) {
        const data = await res.json();
        const items = data.tracks?.items || [];
        const validTracks = items.map((i) => i.track).filter(Boolean);

        if (validTracks.length > 0) {
          state.queue = validTracks;
          state.queueIndex = 0;
          showToast(`Playing playlist: ${data.name || "Playlist"}`);
          playTrack(validTracks[0].uri, validTracks[0]);
          return;
        }
      }
    } catch (e) {
      console.error("Playlist fetch error:", e);
    }

    // Fallback if playlist fetch fails
    try {
      await fetch("/api/player/play", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ context_uri: contextUri }),
      });
      setTimeout(fetchStatus, 500);
    } catch (e) {}
  }

  async function togglePlayPause() {
    const endpoint = state.isPlaying ? "/api/player/pause" : "/api/player/play";
    try {
      await fetch(endpoint, { method: "POST" });
      state.isPlaying = !state.isPlaying;
      const playIconHref = state.isPlaying ? "#i-pause" : "#i-play";
      npPlayIcon.setAttribute("href", playIconHref);
      miniPlayIcon.setAttribute("href", playIconHref);
      document.body.classList.toggle("playing", state.isPlaying);
      setTimeout(fetchStatus, 300);
    } catch (e) {
      console.error("Toggle error:", e);
    }
  }

  async function nextTrack() {
    if (state.queue && state.queue.length > 0) {
      if (state.shuffle) {
        state.queueIndex = Math.floor(Math.random() * state.queue.length);
      } else {
        state.queueIndex = (state.queueIndex + 1) % state.queue.length;
      }
      const nextT = state.queue[state.queueIndex];
      playTrack(nextT.uri, nextT);
      return;
    }

    // Play next quick pick card as fallback
    const cards = Array.from(document.querySelectorAll("#homeQuickPicks .track-card"));
    if (cards.length > 0) {
      let currentIdx = -1;
      if (state.currentTrack) {
        currentIdx = cards.findIndex(c => c.querySelector(".track-title")?.textContent === state.currentTrack.name);
      }
      const nextIdx = (currentIdx + 1) % cards.length;
      cards[nextIdx].click();
      return;
    }

    try {
      await fetch("/api/player/next", { method: "POST" });
      setTimeout(fetchStatus, 300);
    } catch (e) {
      console.error("Next error:", e);
    }
  }

  async function prevTrack() {
    if (state.queue && state.queue.length > 0) {
      state.queueIndex = (state.queueIndex - 1 + state.queue.length) % state.queue.length;
      const prevT = state.queue[state.queueIndex];
      playTrack(prevT.uri, prevT);
      return;
    }

    const cards = Array.from(document.querySelectorAll("#homeQuickPicks .track-card"));
    if (cards.length > 0) {
      let currentIdx = 0;
      if (state.currentTrack) {
        currentIdx = cards.findIndex(c => c.querySelector(".track-title")?.textContent === state.currentTrack.name);
      }
      const prevIdx = (currentIdx - 1 + cards.length) % cards.length;
      cards[prevIdx].click();
      return;
    }
    try {
      await fetch("/api/player/previous", { method: "POST" });
      setTimeout(fetchStatus, 300);
    } catch (e) {
      console.error("Prev error:", e);
    }
  }

  async function seekToMs(positionMs) {
    state.progressMs = positionMs;
    state.lastUpdateTs = performance.now();
    try {
      await fetch(`/api/player/seek?position_ms=${positionMs}`, { method: "POST" });
    } catch (e) {}
  }

  async function setVolume(percent) {
    state.volume = percent;
    try {
      await fetch(`/api/player/volume?volume_percent=${percent}`, { method: "POST" });
    } catch (e) {}
  }

  // --- Search Execution ---
  let searchTimer = null;
  function handleSearchInput(e) {
    const q = e.target.value.trim();
    if (searchClearBtn) searchClearBtn.style.display = q ? "block" : "none";

    clearTimeout(searchTimer);
    if (!q) {
      searchResultsSection.style.display = "none";
      exploreBrowseSection.style.display = "block";
      return;
    }

    searchTimer = setTimeout(() => executeSearch(q), 350);
  }

  async function executeSearch(query) {
    try {
      const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
      const data = await res.json();

      searchResultsSection.style.display = "block";
      exploreBrowseSection.style.display = "none";

      // Render Tracks
      searchTracksList.innerHTML = "";
      if (data.tracks && data.tracks.items) {
        data.tracks.items.slice(0, 10).forEach((track, idx) => {
          const row = document.createElement("div");
          row.className = "track-row";
          const coverUrl = track.album?.images?.[2]?.url || track.album?.images?.[0]?.url || "/static/logo.png";
          const artistNames = track.artists?.map((a) => a.name).join(", ") || "Unknown Artist";

          row.innerHTML = `
            <span class="track-row-num">${idx + 1}</span>
            <img src="${coverUrl}" alt="${track.name}" loading="lazy" />
            <div class="track-meta">
              <div class="track-title">${track.name}</div>
              <div class="track-artist">${artistNames}</div>
            </div>
            <div class="track-duration">${formatTime(track.duration_ms)}</div>
          `;

          row.addEventListener("click", () => playTrack(track.uri, track));
          searchTracksList.appendChild(row);
        });
      }

      // Render Playlists & Albums
      searchContextsGrid.innerHTML = "";
      const contexts = [
        ...(data.playlists?.items || []),
        ...(data.albums?.items || []),
      ].slice(0, 10);

      contexts.forEach((ctx) => {
        if (!ctx) return;
        const card = document.createElement("div");
        card.className = "album-card";
        const coverUrl = ctx.images?.[0]?.url || "/static/logo.png";

        card.innerHTML = `
          <div class="album-cover-wrap">
            <img src="${coverUrl}" alt="${ctx.name}" loading="lazy" />
            <div class="album-play-overlay">
              <svg width="18" height="18"><use href="#i-play"/></svg>
            </div>
          </div>
          <div class="album-title">${ctx.name}</div>
          <div class="album-sub">${ctx.artists?.[0]?.name || ctx.owner?.display_name || "Spotify"}</div>
        `;

        card.addEventListener("click", () => playContext(ctx.uri));
        searchContextsGrid.appendChild(card);
      });
    } catch (e) {
      console.error("Search error:", e);
    }
  }

  // --- Event Listeners Setup ---
  function setupEventListeners() {
    // Navigation Tabs (Desktop & Mobile Dock)
    navTabs.forEach((tab) => {
      tab.addEventListener("click", () => switchTab(tab.dataset.tab));
    });
    document.querySelectorAll(".dock-tab").forEach((tab) => {
      tab.addEventListener("click", () => switchTab(tab.dataset.tab));
    });

    document.getElementById("brandBtn")?.addEventListener("click", () => switchTab("home"));
    document.getElementById("btnCollapseNp")?.addEventListener("click", () => switchTab("home"));
    btnGoExplore?.addEventListener("click", () => switchTab("explore"));
    seeAllLiked?.addEventListener("click", () => switchTab("library"));
    miniOpenNp?.addEventListener("click", () => switchTab("nowplaying"));
    miniLyricsToggle?.addEventListener("click", () => switchTab("nowplaying"));

    // Playback Buttons
    npPlayPauseBtn?.addEventListener("click", togglePlayPause);
    miniPlayPauseBtn?.addEventListener("click", togglePlayPause);
    npNextBtn?.addEventListener("click", nextTrack);
    miniNextBtn?.addEventListener("click", nextTrack);
    npPrevBtn?.addEventListener("click", prevTrack);
    miniPrevBtn?.addEventListener("click", prevTrack);
    npLikeBtn?.addEventListener("click", toggleLike);
    miniLikeBtn?.addEventListener("click", toggleLike);
    npShuffleBtn?.addEventListener("click", toggleShuffle);
    miniShuffleBtn?.addEventListener("click", toggleShuffle);
    npRepeatBtn?.addEventListener("click", toggleRepeat);
    miniRepeatBtn?.addEventListener("click", toggleRepeat);

    // Settings Modal
    const settingsModal = document.getElementById("settingsModal");
    const userProfileBtn = document.getElementById("userProfileBtn");
    const closeSettingsBtn = document.getElementById("closeSettingsBtn");
    const btnCancelConfig = document.getElementById("btnCancelConfig");
    const btnSaveConfig = document.getElementById("btnSaveConfig");
    const cfgClientId = document.getElementById("cfgClientId");
    const cfgClientSecret = document.getElementById("cfgClientSecret");

    async function openSettings() {
      try {
        const res = await fetch("/api/config");
        const data = await res.json();
        if (data.client_id) cfgClientId.value = data.client_id;
        if (data.has_secret) cfgClientSecret.placeholder = "•••••••••••••••• (Secret saved)";
      } catch (e) {}
      settingsModal.style.display = "flex";
    }

    // Mobile Sync Modal
    const mobileModal = document.getElementById("mobileModal");
    const btnMobileSync = document.getElementById("btnMobileSync");
    const closeMobileBtn = document.getElementById("closeMobileBtn");

    btnMobileSync?.addEventListener("click", () => {
      mobileModal.style.display = "flex";
    });
    closeMobileBtn?.addEventListener("click", () => {
      mobileModal.style.display = "none";
    });

    userProfileBtn?.addEventListener("click", openSettings);
    closeSettingsBtn?.addEventListener("click", () => settingsModal.style.display = "none");
    btnCancelConfig?.addEventListener("click", () => settingsModal.style.display = "none");

    btnSaveConfig?.addEventListener("click", async () => {
      const cid = cfgClientId.value.trim();
      const csec = cfgClientSecret.value.trim();
      if (!cid) {
        showToast("Please enter a Client ID");
        return;
      }
      showToast("Saving Spotify credentials...");
      try {
        await fetch("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ client_id: cid, client_secret: csec }),
        });
        settingsModal.style.display = "none";
        // Start login flow with new client ID
        const res = await fetch("/api/auth/start");
        const data = await res.json();
        if (data.url) {
          window.location.href = data.url;
        }
      } catch (e) {
        showToast("Error saving config: " + e.message);
      }
    });

    // Seekbars
    function handleSeekClick(e, barEl) {
      if (!state.durationMs) return;
      const rect = barEl.getBoundingClientRect();
      const clickX = e.clientX - rect.left;
      const pct = Math.max(0, Math.min(1, clickX / rect.width));
      const targetMs = Math.round(pct * state.durationMs);
      seekToMs(targetMs);
    }

    npSeekbar?.addEventListener("click", (e) => handleSeekClick(e, npSeekbar));
    miniSeekbar?.addEventListener("click", (e) => handleSeekClick(e, miniSeekbar));

    // Volume Slider
    volumeSlider?.addEventListener("input", (e) => {
      setVolume(e.target.value);
    });

    // Explore / Search
    exploreSearchInput?.addEventListener("input", handleSearchInput);
    searchClearBtn?.addEventListener("click", () => {
      exploreSearchInput.value = "";
      exploreSearchInput.dispatchEvent(new Event("input"));
    });

    genreCards.forEach((card) => {
      card.addEventListener("click", () => {
        exploreSearchInput.value = card.dataset.query;
        exploreSearchInput.dispatchEvent(new Event("input"));
      });
    });

    // Login Flow
    btnStartLogin?.addEventListener("click", async () => {
      authStatusText.textContent = "Connecting to Spotify...";
      try {
        const res = await fetch("/api/auth/start");
        const data = await res.json();
        if (data.url) {
          window.open(data.url, "_blank");
          authStatusText.textContent = "Authorize Vers in the opened tab, then return here.";
        }
      } catch (e) {
        authStatusText.textContent = "Error connecting: " + e.message;
      }
    });

    btnPlayFeatured?.addEventListener("click", () => {
      const firstCard = homeQuickPicks?.querySelector(".track-card");
      if (firstCard) firstCard.click();
      else showToast("No tracks available to play.");
    });

    btnPlayAllLiked?.addEventListener("click", () => {
      btnPlayFeatured?.click();
    });
  }

  // Init
  document.addEventListener("DOMContentLoaded", () => {
    try {
      const savedUser = localStorage.getItem("vers_user");
      if (savedUser) onLoginSuccess(JSON.parse(savedUser));
    } catch (e) {}

    setupEventListeners();
    fetchStatus();
    setInterval(fetchStatus, 3500);
    requestAnimationFrame(animationLoop);
  });
})();
