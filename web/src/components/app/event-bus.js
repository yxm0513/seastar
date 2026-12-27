// Lightweight Vue 3 compatible event bus (replaces the removed `new Vue()` bus)
const listeners = new Map();

export const EventBus = {
  $on(event, handler) {
    if (!listeners.has(event)) listeners.set(event, new Set());
    listeners.get(event).add(handler);
  },
  $off(event, handler) {
    if (handler) {
      listeners.get(event)?.delete(handler);
    } else {
      listeners.delete(event);
    }
  },
  $emit(event, ...args) {
    for (const handler of listeners.get(event) || []) {
      handler(...args);
    }
  },
};
