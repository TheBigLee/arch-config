-- Record the effective Hyprland Lua config without running Hyprland.
--
-- usage: lua5.4 hypr-lua-record.lua <config_home>   (loads <config_home>/hypr/hyprland.lua)
--
-- Runs the config with a stub `hl` API that records every call, then prints
-- the merged result as deterministic JSON:
--   config        hl.config() tables deep-merged in call order (last wins)
--   binds         "<submap>|<MODS> + <key>" -> list of {action, opts, seq}; hl.unbind removes
--   env, curves, animations (by leaf), monitors (merged by output),
--   window_rules / layer_rules / workspace_rules (in order),
--   exec          commands run at load or from "hyprland.start" handlers,
--   events        other hl.on() event names (handlers are not run)
--   shell         os.execute / io.popen commands issued while loading (not run)
-- Bind entries carry `seq` (order of the effective bind call); diff tools ignore it.
-- File reads are real; file writes, os.execute and io.popen are stubbed.
-- Lua functions passed as actions serialise as "<function>".

local config_home = assert(arg[1], "usage: hypr-lua-record.lua <config_home>")
local hypr_dir = config_home .. "/hypr"

local state = {
  config = {}, binds = {}, env = {}, curves = {}, animations = {}, monitors = {},
  window_rules = {}, layer_rules = {}, workspace_rules = {}, gestures = {},
  exec = {}, dispatch = {}, events = {}, shell = {},
}
local bind_seq = 0
local start_handlers = {}
local current_submap = ""

-- ---------------------------------------------------------------- helpers

local function deep_merge(dst, src)
  for k, v in pairs(src) do
    if type(v) == "table" and type(dst[k]) == "table" then
      deep_merge(dst[k], v)
    elseif type(v) == "table" then
      dst[k] = deep_merge({}, v)
    else
      dst[k] = v
    end
  end
  return dst
end

local function normalise_chord(mods, key)
  local chord = key and (mods .. " + " .. key) or mods
  local parts = {}
  for p in chord:gmatch("[^+]+") do
    parts[#parts + 1] = p:match("^%s*(.-)%s*$")
  end
  local k = table.remove(parts)
  local m = {}
  for _, p in ipairs(parts) do
    if p ~= "" then m[#m + 1] = p:upper() end
  end
  table.sort(m)
  m[#m + 1] = k
  return table.concat(m, " + ")
end

-- Dispatcher proxies: hl.dsp.window.fullscreen{...} -> {dsp = "window.fullscreen", args = {...}}
local function dsp_proxy(path)
  return setmetatable({}, {
    __index = function(_, k)
      return dsp_proxy(path == "" and k or (path .. "." .. k))
    end,
    __call = function(_, ...)
      return { dsp = path, args = { ... } }
    end,
  })
end

-- ---------------------------------------------------------------- hl stub

local hl = {}

function hl.config(t) deep_merge(state.config, t) end
function hl.env(k, v) state.env[k] = v end
function hl.curve(name, def) state.curves[name] = def end
local anim_seq = 0
function hl.animation(t)
  -- Order matters (a parent leaf set after a child overrides it): keep `seq`.
  anim_seq = anim_seq + 1
  local rec = deep_merge({}, t)
  rec.seq = anim_seq
  state.animations[t.leaf or tostring(anim_seq)] = rec
end
function hl.window_rule(t) state.window_rules[#state.window_rules + 1] = t end
function hl.layer_rule(t) state.layer_rules[#state.layer_rules + 1] = t end
function hl.workspace_rule(t) state.workspace_rules[#state.workspace_rules + 1] = t end
function hl.gesture(...) state.gestures[#state.gestures + 1] = { ... } end
function hl.exec_cmd(cmd) state.exec[#state.exec + 1] = cmd end
function hl.dispatch(d) state.dispatch[#state.dispatch + 1] = d end

function hl.monitor(t)
  local out = t.output or "*"
  state.monitors[out] = deep_merge(state.monitors[out] or {}, t)
end

function hl.bind(chord, action, opts, extra)
  -- Accept both bind("MODS + KEY", action, opts) and bind("MODS", "KEY", action, opts).
  local key
  if type(action) == "string" and (type(opts) ~= "table" or extra ~= nil) then
    key, action, opts = action, opts, extra
  end
  bind_seq = bind_seq + 1
  -- Hyprland keeps every bind on a chord (e.g. two actions on ALT+Tab).
  local k = current_submap .. "|" .. normalise_chord(chord, key)
  state.binds[k] = state.binds[k] or {}
  table.insert(state.binds[k], { action = action, opts = opts or {}, seq = bind_seq })
end

function hl.unbind(chord, key)
  state.binds[current_submap .. "|" .. normalise_chord(chord, key)] = nil
end

function hl.define_submap(name, a, b)
  local body = type(a) == "function" and a or b
  local prev = current_submap
  current_submap = name
  if body then body() end
  current_submap = prev
end

function hl.on(event, fn)
  if event == "hyprland.start" then
    start_handlers[#start_handlers + 1] = fn
  else
    state.events[#state.events + 1] = event
  end
end

function hl.get_config() return nil end
function hl.get_monitors() return {} end
function hl.get_active_monitor() return nil end
function hl.get_active_workspace() return nil end
function hl.get_active_window() return nil end

hl.dsp = dsp_proxy("")

-- Unknown top-level API: record the call, return nil.
setmetatable(hl, {
  __index = function(_, k)
    return function(...)
      state.dispatch[#state.dispatch + 1] = { unknown_api = k, args = { ... } }
    end
  end,
})
_G.hl = hl

-- ---------------------------------------------------------------- sandbox

local real_open = io.open
io.open = function(path, mode)
  if mode and mode:find("[wa+]") then return nil, "writes disabled in recorder" end
  return real_open(path, mode)
end
io.popen = function(cmd)
  state.shell[#state.shell + 1] = "popen: " .. tostring(cmd)
  return { read = function() return "" end, lines = function() return function() end end, close = function() return true end }
end
os.execute = function(cmd)
  state.shell[#state.shell + 1] = "execute: " .. tostring(cmd)
  return true, "exit", 0
end

local real_getenv = os.getenv
os.getenv = function(k)
  if k == "XDG_CONFIG_HOME" then return config_home end
  -- Fixed value: run-once markers must not depend on the live session.
  if k == "HYPRLAND_INSTANCE_SIGNATURE" then return "recorder" end
  if k == "HOME" and config_home:match("/%.config$") then return config_home:gsub("/%.config$", "") end
  return real_getenv(k)
end

-- ---------------------------------------------------------------- run

local ok, err = pcall(dofile, hypr_dir .. "/hyprland.lua")
if not ok then
  io.stderr:write("config error: " .. tostring(err) .. "\n")
  os.exit(1)
end
for _, fn in ipairs(start_handlers) do
  local ok2, err2 = pcall(fn)
  if not ok2 then io.stderr:write("start handler error: " .. tostring(err2) .. "\n") end
end

-- Function binds: run each one in the stub and record what it does
-- ({effects = [...]}) instead of an opaque "<function>".
local function capture_effects(fn)
  local saved_exec, saved_dispatch, saved_config = state.exec, state.dispatch, state.config
  state.exec, state.dispatch, state.config = {}, {}, {}
  local ok_fn, err_fn = pcall(fn)
  local effects = { exec = state.exec, dispatch = state.dispatch, config = state.config }
  if not ok_fn then effects.error = tostring(err_fn):gsub("^.-:%d+: ", "") end
  state.exec, state.dispatch, state.config = saved_exec, saved_dispatch, saved_config
  return { effects = effects }
end
local bind_keys = {}
for k in pairs(state.binds) do bind_keys[#bind_keys + 1] = k end
table.sort(bind_keys)
for _, k in ipairs(bind_keys) do
  for _, b in ipairs(state.binds[k]) do
    if type(b.action) == "function" then b.action = capture_effects(b.action) end
  end
end

-- monitors map -> list sorted by output
local mons = {}
for _, m in pairs(state.monitors) do mons[#mons + 1] = m end
table.sort(mons, function(a, b) return tostring(a.output) < tostring(b.output) end)
state.monitors = mons

-- ---------------------------------------------------------------- JSON out

local function is_array(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  for i = 1, n do if t[i] == nil then return false end end
  return true
end

local function encode(v, seen)
  local t = type(v)
  if t == "nil" then return "null"
  elseif t == "boolean" then return tostring(v)
  elseif t == "number" then
    if v == math.floor(v) and math.abs(v) < 2^53 then return string.format("%d", v) end
    return string.format("%.10g", v)
  elseif t == "string" then
    return '"' .. v:gsub('[%c"\\]', function(c)
      return ({ ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\t"] = "\\t" })[c]
        or string.format("\\u%04x", c:byte())
    end) .. '"'
  elseif t == "function" then return '"<function>"'
  elseif t == "table" then
    seen = seen or {}
    if seen[v] then return '"<cycle>"' end
    seen[v] = true
    local out
    if is_array(v) then
      local items = {}
      for i = 1, #v do items[i] = encode(v[i], seen) end
      out = "[" .. table.concat(items, ",") .. "]"
    else
      local keys = {}
      for k in pairs(v) do keys[#keys + 1] = tostring(k) end
      table.sort(keys)
      local items = {}
      for _, k in ipairs(keys) do
        local val = v[k]
        if val == nil then val = v[tonumber(k)] end
        items[#items + 1] = encode(k) .. ":" .. encode(val, seen)
      end
      out = "{" .. table.concat(items, ",") .. "}"
    end
    seen[v] = nil
    return out
  end
  return '"<' .. t .. '>"'
end

io.write(encode(state), "\n")
