chrome.action.onClicked.addListener((tab) => {
  const page = new URL(chrome.runtime.getURL('download.html'));
  if (tab.url && tab.url.startsWith('https://')) page.searchParams.set('url', tab.url);
  chrome.tabs.create({url: page.href});
});

chrome.runtime.onInstalled.addListener(details => {
  if (details.reason === 'install') chrome.tabs.create({url: chrome.runtime.getURL('download.html')});
});
