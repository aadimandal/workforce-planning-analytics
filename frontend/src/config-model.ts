export type Role = {role_id:string; hourly_cost:number; maximum_headcount:number|null; [key:string]:unknown};
export type Rule = {role_id:string; type:string; minimum_headcount?:number; demand_units_per_worker?:number; threshold?:number; [key:string]:unknown};
export type RoleConfig = {roles:Role[]; coverage_rules:Rule[]; role_definitions?:Record<string, Record<string, unknown>>;
  fixed_coverage_windows?:Array<{eligible_roles:string[]; [key:string]:unknown}>;
  location_overrides?:Record<string, {coverage_rules?:Rule[]; [key:string]:unknown}>};

const definitionName = (definition:Record<string, unknown>) => String(definition.name ?? '').trim();

export function preparationSettings(config:Record<string, unknown>):string {
  const keys = ['bucket_minutes', 'operating_hours', 'closed_weekdays', 'closed_dates',
    'closed_date_ranges', 'special_operating_hours', 'location_overrides'];
  return JSON.stringify(Object.fromEntries(keys.map(key => [key, config[key]])));
}

/** Keep the engine's legacy role_definitions precedence while preserving unknown fields. */
export function editRole<T extends RoleConfig>(config:T, index:number, field:keyof Role, value:unknown):T {
  const original = config.roles[index];
  if (field === 'role_id' && config.roles.some((role, i) => i !== index && role.role_id === String(value)))
    throw new Error('Role names must be unique.');
  const roles = config.roles.map((role, i) => i === index ? {...role, [field]:value} : role);
  const coverage_rules = field === 'role_id'
    ? config.coverage_rules.map(rule => rule.role_id === original.role_id ? {...rule, role_id:String(value)} : rule)
    : config.coverage_rules;
  let role_definitions = config.role_definitions;
  if (role_definitions) {
    if (Object.values(role_definitions).filter(definition => definitionName(definition) === original.role_id).length !== 1)
      throw new Error('Legacy role names must be unique before editing.');
    role_definitions = Object.fromEntries(Object.entries(role_definitions).map(([key, definition]) =>
      [key, definitionName(definition) === original.role_id ? {...definition, [field === 'role_id' ? 'name' : field]:value} : definition]));
  }
  const fixed_coverage_windows = field === 'role_id' && config.fixed_coverage_windows?.map(window =>
    ({...window, eligible_roles:window.eligible_roles.map(role => role === original.role_id ? String(value) : role)}));
  const location_overrides = field === 'role_id' && config.location_overrides && Object.fromEntries(
    Object.entries(config.location_overrides).map(([location, override]) => [location,
      override.coverage_rules ? {...override, coverage_rules:override.coverage_rules.map(rule =>
        rule.role_id === original.role_id ? {...rule, role_id:String(value)} : rule)} : override]));
  return {...config, roles, coverage_rules, ...(role_definitions ? {role_definitions} : {}),
    ...(fixed_coverage_windows ? {fixed_coverage_windows} : {}), ...(location_overrides ? {location_overrides} : {})};
}

export function editRule<T extends RoleConfig>(config:T, index:number, field:keyof Rule, value:unknown):T {
  const original = config.coverage_rules[index];
  const coverage_rules = config.coverage_rules.map((rule, i) => i === index ? {...rule, [field]:value} : rule);
  let role_definitions = config.role_definitions;
  if (role_definitions) {
    // A legacy definition encodes one rule and role as a single unit; changing its role requires a full remap.
    if (field === 'role_id') throw new Error('Rename the role to change a legacy rule’s role.');
    if (Object.values(role_definitions).filter(definition => definitionName(definition) === original.role_id).length !== 1)
      throw new Error('Legacy role names must be unique before editing.');
    role_definitions = Object.fromEntries(Object.entries(role_definitions).map(([key, definition]) =>
      [key, definitionName(definition) === original.role_id ? {...definition, [field === 'type' ? 'rule_type' : field]:value} : definition]));
  }
  return {...config, coverage_rules, ...(role_definitions ? {role_definitions} : {})};
}
