/*
  On an Android phone, a product's Google Play button comes first and becomes
  the main button, ahead of a download the phone can't run (Windows installers).

  The page marks the two buttons with data-primary-on-android and
  data-primary-off-android; everywhere else it stays exactly as rendered.
*/
(function () {
  "use strict";

  var android = /Android/i.test(navigator.userAgent) ||
    (navigator.userAgentData && navigator.userAgentData.platform === "Android");
  if (!android) return;

  var play = document.querySelector("[data-primary-on-android]");
  var other = document.querySelector("[data-primary-off-android]");
  if (!play || !other) return;

  play.classList.replace("btn-outline", "btn-primary");
  other.classList.replace("btn-primary", "btn-outline");
  other.parentNode.insertBefore(play, other);
})();
