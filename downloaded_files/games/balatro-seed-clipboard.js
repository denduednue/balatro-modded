window.BalatroSeedClipboard = {
  async readClipboard() {
    if (!navigator.clipboard || typeof navigator.clipboard.readText !== "function") return "";
    try {
      return await navigator.clipboard.readText();
    } catch (error) {
      console.warn("[SeedClipboard] Clipboard read was unavailable.", error);
      return "";
    }
  }
};
