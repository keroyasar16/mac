(function (root) {
    const same = (a, b) => String(a || '').trim().normalize('NFKC').toLocaleLowerCase('tr-TR') === String(b || '').trim().normalize('NFKC').toLocaleLowerCase('tr-TR');
    function sync(saved, matches) {
        const seen = new Set();
        return saved.map((old) => {
            let candidates = matches.filter((m) => String(m.match_id) === String(old.match_id));
            if (!candidates.length && old.iddaa_event_id) candidates = matches.filter((m) => String(m.iddaa_event_id) === String(old.iddaa_event_id) && m.date === old.date);
            if (!candidates.length) candidates = matches.filter((m) => m.date === old.date && same(m.home, old.home) && same(m.away, old.away) && m.time === old.time);
            return candidates.length === 1 ? { ...old, ...candidates[0], favorite_fresh: true } : { ...old, favorite_fresh: false };
        }).filter((match) => { const key = String(match.match_id); if (seen.has(key)) return false; seen.add(key); return true; });
    }
    root.GoalcheckFavorites = { sync };
})(globalThis);
