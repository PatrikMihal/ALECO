/* Who runs the site and where people write. A plain script: app.js and pre-farmarov/farmers.js use window.AlecoContact.
   The address is put together here rather than written into a page, so simple address harvesters miss it. */
(() => {
  "use strict";

  const OPERATOR = "Patrik Mihal";
  const CONTACT = ["patrikmihal.dev", "gmail.com"].join("@");

  /** A link that opens a new e-mail to us with this subject and text. */
  const mailto = (subject, body) => `mailto:${CONTACT}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body.replace(/\n/g, "\r\n"))}`;

  globalThis.AlecoContact = { OPERATOR, CONTACT, mailto };
})();
