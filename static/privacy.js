document.getElementById('clear-preferences')?.addEventListener('click', () => {
  const status = document.getElementById('clear-status');
  try {
    localStorage.removeItem('maccek-favorite-matches');
    localStorage.removeItem('maccek-open-groups');
    status.textContent = 'Bu cihazdaki favoriler ve açık grup tercihleri silindi.';
  } catch { status.textContent = 'Depolamaya erişilemedi. Tarayıcı veya uygulama ayarlarından site verilerini silebilirsiniz.'; }
});
