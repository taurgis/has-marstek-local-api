<!--
  Official yellow "Buy me a coffee" button, in the navbar slot that follows
  the GitHub icon. The image is Buy Me a Coffee's v2 default-yellow button
  (https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png), kept in
  public/ so the site does not depend on that CDN at request time, and scaled
  to the 64px nav bar.
  https://vitepress.dev/guide/extending-default-theme#layout-slots
-->
<template>
  <a
    class="buy-me-a-coffee"
    href="https://buymeacoffee.com/taurgis"
    target="_blank"
    rel="noopener"
  >
    <img src="/buy-me-a-coffee.png" alt="Buy me a coffee" width="143" height="40" />
  </a>
</template>

<style scoped>
.buy-me-a-coffee {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  margin-left: 16px;
  margin-right: 2px;
  line-height: 0;
  text-decoration: none;
  border-radius: 8px;
}

.buy-me-a-coffee img {
  display: block;
  height: 40px;
  width: auto;
}

@media (max-width: 767px) {
  .buy-me-a-coffee {
    margin-left: 0;
    margin-right: 0;
  }

  .buy-me-a-coffee img {
    height: 32px;
  }
}
</style>
