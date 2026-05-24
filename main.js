document.addEventListener("DOMContentLoaded", function () {
  // Auto-dismiss alerts after 4 seconds
  document.querySelectorAll(".alert").forEach(function (alert) {
    setTimeout(function () {
      alert.style.transition = "opacity .4s";
      alert.style.opacity = "0";
      setTimeout(function () { alert.remove(); }, 400);
    }, 4000);
  });
});
