document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".alert").forEach((alert) => {
    window.setTimeout(() => {
      if (alert.classList.contains("show")) {
        bootstrap.Alert.getOrCreateInstance(alert).close();
      }
    }, 6500);
  });

  const chartCanvas = document.getElementById("cashflowChart");
  const chartDataElement = document.getElementById("cashflow-chart-data");
  if (!chartCanvas || !chartDataElement || !window.Chart) {
    return;
  }

  const chartData = JSON.parse(chartDataElement.textContent);
  const formatINR = (amount) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);

  new window.Chart(chartCanvas, {
    type: "bar",
    data: {
      labels: chartData.labels,
      datasets: [
        {
          label: "Deposits",
          data: chartData.deposits.map(Number),
          backgroundColor: "rgba(49, 194, 207, .78)",
          borderRadius: 5,
          maxBarThickness: 26,
        },
        {
          label: "Withdrawals",
          data: chartData.withdrawals.map(Number),
          backgroundColor: "rgba(13, 42, 74, .74)",
          borderRadius: 5,
          maxBarThickness: 26,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { intersect: false, mode: "index" },
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: { usePointStyle: true, pointStyle: "circle", boxWidth: 7, color: "#64758a" },
        },
        tooltip: { callbacks: { label: (context) => `${context.dataset.label}: ${formatINR(context.parsed.y)}` } },
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: "#8290a1" } },
        y: {
          beginAtZero: true,
          grid: { color: "#edf1f4" },
          ticks: { color: "#8290a1", callback: (value) => formatINR(value) },
        },
      },
    },
  });
});
