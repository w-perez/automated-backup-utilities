(() => {
  const mixes = [];
  const seen = new Set();

  document.querySelectorAll('a[href*="list=RD"]').forEach(link => {
    const title = (link.title || link.textContent || "").trim();
    if (title.startsWith("Mix - ")) {
      const listId = new URL(link.href).searchParams.get("list");
      if (listId && !seen.has(listId)) {
        seen.add(listId);
        mixes.push({
          title,
          url: `https://youtube.com{listId}`,
          list_id: listId,
          my_link: link.href
        });
      }
    }
  });

  console.table(mixes);
  copy(JSON.stringify(mixes, null, 2));
  console.log(`Copied ${mixes.length} "Mix - " playlists to your clipboard!`);
})();

// Different version
copy(
  [...new Map(
    Array.from(document.querySelectorAll('ytd-rich-item-renderer, ytd-grid-playlist-renderer, yt-lockup-view-model'))
      .filter(card => {
        const rect = card.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      })
      .map(card => {
        const link = card.querySelector('a[href*="list="]');
        if (!link) return null;

        const id = new URL(link.href).searchParams.get('list');
        const titleEl = card.querySelector('#video-title, h3, .yt-lockup-metadata-view-model__title');
        const title = (titleEl ? titleEl.innerText : link.innerText).trim();

        return (id && title)
          ? [id, title + ' - https://youtube.com' + id]
          : null;
      })
      .filter(Boolean)
  ).values()].join('\n')
);

// JSON version of above

copy(
  JSON.stringify(
    [...new Map(
      Array.from(document.querySelectorAll('ytd-rich-item-renderer, ytd-grid-playlist-renderer, yt-lockup-view-model'))
        .filter(card => {
          const rect = card.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        })
        .map(card => {
          const link = card.querySelector('a[href*="list="]');
          if (!link) return null;

          const id = new URL(link.href).searchParams.get('list');
          const titleEl = card.querySelector('#video-title, h3, .yt-lockup-metadata-view-model__title');
          const title = (titleEl ? titleEl.innerText : link.innerText).trim();

          return (id && title)
            ? [id, { Title: title, playlist_id: id }]
            : null;
        })
        .filter(Boolean)
    ).values()],
    null,
    2
  )
);
