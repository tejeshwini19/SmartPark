document.addEventListener('DOMContentLoaded', () => {
  // Payment method selection.
  const methodRadios = document.querySelectorAll('input[name="method_choice"]');
  const methodField = document.getElementById('payment_method');
  const upiPanel = document.getElementById('upi-panel');
  const cardPanel = document.getElementById('card-panel');
  const utrInput = document.querySelector('input[name="utr_number"]');
  const cardInputs = ['card_name', 'card_number', 'expiry', 'cvv']
    .map((name) => document.querySelector(`[name="${name}"]`))
    .filter(Boolean);

  function updatePaymentMethod() {
    if (!methodRadios.length || !methodField) return;
    const selected = document.querySelector('input[name="method_choice"]:checked');
    const method = selected ? selected.value : 'UPI';
    methodField.value = method;
    if (upiPanel) upiPanel.hidden = method !== 'UPI';
    if (cardPanel) cardPanel.hidden = method !== 'CARD_DEMO';
    if (utrInput) utrInput.required = method === 'UPI';
    cardInputs.forEach((input) => { input.required = method === 'CARD_DEMO'; });
  }
  methodRadios.forEach((radio) => radio.addEventListener('change', updatePaymentMethod));
  updatePaymentMethod();

  // Live parking board: compare the server's current database state every 10 seconds.
  const liveBoard = document.querySelector('[data-live-parking-board]');
  if (liveBoard) {
    const statusUrl = liveBoard.dataset.statusUrl;
    const initialSignature = liveBoard.dataset.signature;
    const updatedLabel = liveBoard.querySelector('[data-live-updated]');
    let checking = false;

    async function checkParkingStatus() {
      if (checking || document.visibilityState === 'hidden') return;
      checking = true;
      try {
        const response = await fetch(statusUrl, {
          method: 'GET',
          headers: { 'Accept': 'application/json' },
          cache: 'no-store'
        });
        if (!response.ok) return;
        const data = await response.json();
        if (data.signature !== initialSignature) {
          window.location.reload();
          return;
        }
        if (updatedLabel) updatedLabel.textContent = `Last checked ${data.checked_at}`;
      } catch (error) {
        if (updatedLabel) updatedLabel.textContent = 'Live update reconnecting…';
      } finally {
        checking = false;
      }
    }

    checkParkingStatus();
    window.setInterval(checkParkingStatus, 10000);

    // Keep the overstay timer moving between server checks.
    const overdueElements = liveBoard.querySelectorAll('[data-overdue-counter]');
    const loadedAt = Date.now();
    const initialDurations = Array.from(overdueElements, (element) =>
      Number(element.closest('[data-overdue-seconds]')?.dataset.overdueSeconds || 0)
    );
    function formatDuration(totalSeconds) {
      const totalMinutes = Math.max(0, Math.floor(totalSeconds / 60));
      const days = Math.floor(totalMinutes / 1440);
      const hours = Math.floor((totalMinutes % 1440) / 60);
      const minutes = totalMinutes % 60;
      if (days) return `${days}d ${hours}h ${minutes}m`;
      if (hours) return `${hours}h ${minutes}m`;
      return `${minutes}m`;
    }
    window.setInterval(() => {
      const extraSeconds = Math.floor((Date.now() - loadedAt) / 1000);
      overdueElements.forEach((element, index) => {
        element.textContent = `Exceeded by ${formatDuration(initialDurations[index] + extraSeconds)}`;
      });
    }, 60000);
  }

  document.querySelectorAll('.flash').forEach((message) => {
    window.setTimeout(() => message.classList.add('flash-fade'), 6500);
  });
});
