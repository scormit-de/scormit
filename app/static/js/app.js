// Gemeinsame Front-End-Utilities (Block 3 — Skelett).
// htmx und Alpine.js werden separat geladen; hier liegt nur leichtgewichtiger
// Glue-Code. In Block 5 kommen Toast-Helper, Modal-Helper, Theme-Toggle dazu.

(function () {
  // Menüs (⋯) in scrollbaren Tabellen: .table-responsive schneidet alles ab,
  // was über ihren Rand hinausgeht — der Eintrag „Löschen“ unten im Menü war
  // in der Benutzerverwaltung so nicht erreichbar. Mit der Popper-Strategie
  // „fixed“ liegt das Menü über der Seite. Das Attribut muss vor Bootstraps
  // eigenem Klick-Handler stehen, daher Capture-Phase; Bootstrap liest es
  // beim Anlegen der Dropdown-Instanz.
  document.addEventListener('click', function (e) {
    var toggle = e.target && e.target.closest && e.target.closest('[data-bs-toggle="dropdown"]');
    if (!toggle || toggle.hasAttribute('data-bs-popper-config')) return;
    if (toggle.closest('.table-responsive')) {
      toggle.setAttribute('data-bs-popper-config', '{"strategy":"fixed"}');
    }
  }, true);

  function csrfToken() {
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  // Globaler fetch-Wrapper, der CSRF-Token automatisch setzt.
  window.HS = {
    fetch: function (url, options) {
      options = options || {};
      options.credentials = options.credentials || 'same-origin';
      options.headers = Object.assign({}, options.headers || {});
      if (['POST', 'PUT', 'PATCH', 'DELETE'].indexOf((options.method || 'GET').toUpperCase()) >= 0) {
        options.headers['X-CSRF-Token'] = csrfToken();
      }
      if (options.json !== undefined) {
        options.headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(options.json);
        delete options.json;
      }
      return fetch(url, options).then(function (r) {
        // Zwei-Faktor-Anmeldung für den Admin-Bereich (services/mfa.py):
        // fehlt die Bestätigung, zur Bestätigungsseite bzw. zur Einrichtung
        // im Profil. Die Antwort geht trotzdem an den Aufrufer zurück.
        if (r.status !== 403) return r;
        return r.clone().json().then(function (j) {
          var code = j && j.error && j.error.code;
          if (code === 'MFA_REQUIRED') {
            var here = location.pathname + location.search;
            var weiter = (location.pathname === '/admin' || location.pathname.indexOf('/admin/') === 0)
              ? '?weiter=' + encodeURIComponent(here) : '';
            location.href = '/admin/bestaetigen' + weiter;
          } else if (code === 'MFA_ENROLMENT_REQUIRED') {
            location.href = '/profil#zwei-faktor';
          }
          return r;
        }, function () { return r; });
      });
    },
    csrfToken: csrfToken,
    logout: async function () {
      // Auch wenn der Server 404/CSRF zurückwirft: Cookie wird beim Redirect
      // ohnehin von der nächsten Login-Page-Logik nicht mehr akzeptiert.
      try {
        await this.fetch('/api/v1/auth/logout', { method: 'POST' });
      } catch (_) { /* still navigate away */ }
      location.href = '/';
    }
  };
})();
