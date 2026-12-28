// Démonstration Orbitoile : le formulaire n'envoie rien et ne garde rien.
document.addEventListener('submit', function (ev) {
  ev.preventDefault();
  var etat = ev.target.querySelector('.etat');
  if (etat) etat.textContent = 'Ceci est une démonstration : aucune demande n’est envoyée ni enregistrée. Pour un site comme celui-ci, rendez-vous sur orbitoile.fr.';
});
// Le menu du téléphone se referme quand on choisit une rubrique.
document.querySelectorAll('.menu-mobile a').forEach(function (a) {
  a.addEventListener('click', function () { a.closest('details').removeAttribute('open'); });
});
