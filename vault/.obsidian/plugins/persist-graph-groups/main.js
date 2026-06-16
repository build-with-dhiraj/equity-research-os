'use strict';

const { Plugin } = require('obsidian');

// Desired graph color groups. Order = priority (first match wins in Obsidian's parser).
// Overrides (narrow hero hubs) first, broad layer bands after. Colors are packed ints: (R<<16)|(G<<8)|B.
const DESIRED_GROUPS = [
  { query: 'path:personas/',                          color: { a: 1, rgb: 15281915 } }, // #E92EFB personas (hero)
  { query: 'path:_moc/themes/',                        color: { a: 1, rgb: 16719993 } }, // #FF2079 theme-MOC hubs
  { query: 'path:_synthesis/',                         color: { a: 1, rgb: 11032055 } }, // #A855F7 synthesis bridges
  { query: 'path:positions/',                          color: { a: 1, rgb: 16436245 } }, // #FACC15 positions
  { query: 'path:mentors/charlie-munger/atomic/',      color: { a: 1, rgb: 1096065  } }, // #10B981 Munger atomics
  { query: 'path:mentors/warren-buffett/atomic/',      color: { a: 1, rgb: 1048463  } }, // #0FFF8F Buffett atomics
  { query: 'path:mentors/charlie-munger/raw/',         color: { a: 1, rgb: 58879    } }, // #00E5FF Munger raw
  { query: 'path:mentors/warren-buffett/raw/',         color: { a: 1, rgb: 2450411  } }, // #2563EB Buffett raw
  { query: 'path:_system/',                            color: { a: 1, rgb: 9741240  } }, // #94A3B8 system / other
];

const REASSERT_INTERVAL_MS = 20000;

function groupsEqual(a, b) {
  if (!Array.isArray(a) || !Array.isArray(b)) return false;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    const x = a[i], y = b[i];
    if (!x || !y || !x.color || !y.color) return false;
    if (x.query !== y.query) return false;
    if (x.color.rgb !== y.color.rgb) return false;
    if (x.color.a !== y.color.a) return false;
  }
  return true;
}

function cloneGroups() {
  return DESIRED_GROUPS.map((g) => ({ query: g.query, color: { a: g.color.a, rgb: g.color.rgb } }));
}

module.exports = class PersistGraphGroupsPlugin extends Plugin {
  async onload() {
    // Re-assert on layout-change and active-leaf-change so freshly opened graph tabs get colored.
    this.registerEvent(this.app.workspace.on('layout-change', () => this.reassert()));
    this.registerEvent(this.app.workspace.on('active-leaf-change', () => this.reassert()));

    // Periodic re-assert defends against external re-saves / sync clobbering graph.json.
    this.registerInterval(window.setInterval(() => this.reassert(), REASSERT_INTERVAL_MS));

    this.addCommand({
      id: 'restore-graph-color-groups',
      name: 'Restore graph color groups',
      callback: () => this.reassert(true),
    });

    // Assert once after Obsidian finishes loading the workspace.
    this.app.workspace.onLayoutReady(() => this.reassert());
  }

  async reassert(force) {
    await this.writeGraphJson(force);
    this.applyToOpenGraphs();
  }

  // Persist into .obsidian/graph.json (the on-disk graph config).
  async writeGraphJson(force) {
    try {
      const path = `${this.app.vault.configDir}/graph.json`;
      const adapter = this.app.vault.adapter;
      let data = {};
      if (await adapter.exists(path)) {
        try {
          data = JSON.parse(await adapter.read(path));
        } catch (e) {
          data = {};
        }
      }
      if (force || !groupsEqual(data.colorGroups, DESIRED_GROUPS)) {
        data.colorGroups = cloneGroups();
        await adapter.write(path, JSON.stringify(data, null, 2));
      }
    } catch (e) {
      console.error('persist-graph-groups: failed writing graph.json', e);
    }
  }

  // Push into any open graph view's in-memory engine so colors appear without a reload.
  applyToOpenGraphs() {
    const leaves = this.app.workspace.getLeavesOfType('graph')
      .concat(this.app.workspace.getLeavesOfType('localgraph'));
    for (const leaf of leaves) {
      const view = leaf && leaf.view;
      const engine = view && (view.engine || (view.dataEngine));
      if (!engine || !engine.options) continue;
      if (groupsEqual(engine.options.colorGroups, DESIRED_GROUPS)) continue;
      engine.options.colorGroups = cloneGroups();
      try {
        if (typeof engine.setOptions === 'function') {
          engine.setOptions(engine.options);
        }
        if (typeof engine.render === 'function') {
          engine.render();
        }
      } catch (e) {
        console.error('persist-graph-groups: failed applying to open graph', e);
      }
    }
  }
};
