document.addEventListener('DOMContentLoaded', function () {
  const salesData = JSON.parse(document.getElementById('sales-chart-data').textContent);
  const paymentData = JSON.parse(document.getElementById('payment-chart-data').textContent);
  const salesCanvas = document.getElementById('salesChart');
  const paymentCanvas = document.getElementById('paymentChart');
  const salesEmpty = salesCanvas.parentElement.querySelector('.chart-empty');
  const paymentEmpty = paymentCanvas.parentElement.querySelector('.chart-empty');

  if (!window.Chart) {
    salesEmpty.hidden = false;
    paymentEmpty.hidden = false;
    return;
  }

  if (salesData.values.some(value => value > 0)) {
    new Chart(salesCanvas, {
      type: 'line',
      data: { labels: salesData.labels, datasets: [{
        label: 'Sales', data: salesData.values, borderColor: '#ff8c00',
        backgroundColor: 'rgba(255,140,0,.14)', fill: true, tension: .2,
        pointRadius: 5, pointHoverRadius: 7, pointBackgroundColor: '#ff8c00',
        pointBorderColor: '#fff', pointBorderWidth: 2, borderWidth: 3
      }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            title: items => salesData.dates[items[0].dataIndex],
            label: item => 'UGX ' + new Intl.NumberFormat('en-UG').format(item.parsed.y)
          } }
        },
        scales: {
          y: { beginAtZero: true, ticks: { callback: value => new Intl.NumberFormat('en-UG', { notation: 'compact' }).format(value) } },
          x: { grid: { display: false } }
        }
      }
    });
  } else {
    salesEmpty.hidden = false;
  }

  if (paymentData.values.length && paymentData.values.some(value => value > 0)) {
    new Chart(paymentCanvas, {
      type: 'doughnut',
      data: { labels: paymentData.labels, datasets: [{
        data: paymentData.values, backgroundColor: paymentData.colors,
        borderColor: '#fff', borderWidth: 3, hoverOffset: 5
      }] },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: '65%',
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: item => {
            const total = item.dataset.data.reduce((sum, value) => sum + value, 0);
            const percent = total ? (item.parsed / total * 100).toFixed(1) : '0.0';
            return `${item.label}: UGX ${new Intl.NumberFormat('en-UG').format(item.parsed)} (${percent}%)`;
          } } }
        }
      }
    });
    const total = paymentData.values.reduce((sum, value) => sum + value, 0);
    document.getElementById('paymentLegend').innerHTML = paymentData.labels.map((label, index) => {
      const percent = total ? (paymentData.values[index] / total * 100).toFixed(1) : '0.0';
      return `<div class="legend-row"><span class="legend-name"><i data-color="${paymentData.colors[index]}"></i>${label}</span><strong>${percent}%</strong></div>`;
    }).join('');
  } else {
    paymentEmpty.hidden = false;
  }
});

