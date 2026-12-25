/* HelpDesk Pro — the dashboard's charts. They read the same analytics endpoint
   the REST API exposes, so what is drawn here is exactly what an integration
   would receive. */
(function () {
  'use strict';

  var css = getComputedStyle(document.documentElement);
  var token = function (name) { return css.getPropertyValue(name).trim(); };
  var escape = function (text) {
    var span = document.createElement('span');
    span.textContent = text;
    return span.innerHTML;
  };

  function bars(target, rows, emptyText) {
    var el = document.getElementById(target);
    if (!rows.length) { el.innerHTML = '<p class="muted">' + emptyText + '</p>'; return; }
    var most = Math.max.apply(null, rows.map(function (row) { return row.count; }).concat(1));
    el.innerHTML = rows.map(function (row) {
      return '<div class="bar ' + (row.cls || '') + '">' +
        '<span class="bar-name">' + escape(row.name) + '</span>' +
        '<span class="bar-n">' + row.count + '</span>' +
        '<span class="meter" aria-hidden="true"><i style="--share: ' + Math.round(row.count / most * 100) + '%"></i></span>' +
        '</div>';
    }).join('');
  }

  fetch('/api/v1/analytics/dashboard/', { credentials: 'same-origin' })
    .then(function (response) {
      if (!response.ok) throw new Error('analytics ' + response.status);
      return response.json();
    })
    .then(function (data) {
      var charts = data.charts;

      var dist = charts.priority_dist;
      bars('priority-bars', [
        { name: 'P1 Critical', count: dist.P1 || 0, cls: 'bar-p1' },
        { name: 'P2 High', count: dist.P2 || 0, cls: 'bar-p2' },
        { name: 'P3 Moderate', count: dist.P3 || 0, cls: 'bar-p3' },
        { name: 'P4 Low', count: dist.P4 || 0, cls: 'bar-p4' },
        { name: 'Untriaged', count: dist['null'] || dist.None || 0, cls: 'bar-none' }
      ].filter(function (row) { return row.count; }), 'No tickets yet.');

      Chart.defaults.font.family = token('--font');
      Chart.defaults.font.size = 14;
      Chart.defaults.color = token('--ink-2');
      var days = charts.daily_volume;
      // A week with nothing raised is said in words, not drawn as empty axes.
      var raised = days.reduce(function (sum, day) { return sum + (day.open || 0) + (day.resolved || 0) + (day.pending || 0); }, 0);
      if (!raised) {
        document.querySelector('.chart-legend').hidden = true;
        document.querySelector('.chart-box').outerHTML = '<div class="chart-empty"><b>No tickets were raised in the last 7 days</b><span>New tickets appear here by the day they were raised.</span></div>';
        return;
      }
      var series = function (key, label, color) {
        return { label: label, data: days.map(function (day) { return day[key]; }), backgroundColor: color, borderRadius: 2, maxBarThickness: 64 };
      };
      new Chart(document.getElementById('volumeChart'), {
        type: 'bar',
        data: {
          labels: days.map(function (day) { return day.date; }),
          datasets: [
            series('open', 'Open', token('--green')),
            series('resolved', 'Resolved', token('--zone-used')),
            Object.assign(series('pending', 'Pending', token('--paper')), { borderColor: token('--ink-3'), borderWidth: 1.5, borderSkipped: false })
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: { backgroundColor: token('--ink'), padding: 10, cornerRadius: 6, boxPadding: 4 }
          },
          scales: {
            x: { stacked: true, grid: { display: false }, border: { color: token('--rule-strong') } },
            y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, grid: { color: token('--rule') }, border: { display: false } }
          }
        }
      });
    })
    .catch(function () {
      [document.getElementById('priority-bars'), document.querySelector('.chart-box')].forEach(function (box) {
        box.innerHTML = '<p class="muted">Could not load this chart. Reload the page to try again.</p>';
      });
    });
})();
