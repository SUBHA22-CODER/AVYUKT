import assert from "node:assert/strict";
import test from "node:test";
import { Announcer } from "../avyukt_backend/static/sound-logic.js";

test("a new warning is said at once, the same one not again and again", () => {
  const announcer = new Announcer();
  assert.equal(announcer.say("person close ahead", 0), true);
  assert.equal(announcer.say("person close ahead", 5000), false);
  assert.equal(announcer.say("person close ahead", 10000), true);
});

test("another warning waits only until the one before has been said", () => {
  const announcer = new Announcer();
  announcer.say("person close ahead", 0);
  assert.equal(announcer.say("car close ahead", 1000), false);
  assert.equal(announcer.say("car close ahead", 2500), true);
});

test("a confirmed hazard interrupts", () => {
  const announcer = new Announcer();
  announcer.say("person close ahead", 0);
  assert.equal(announcer.say("Stationary obstruction ahead", 500, true), true);
});
