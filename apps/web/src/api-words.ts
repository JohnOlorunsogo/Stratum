/** Reads the API description, for the page about it. */

export interface Schema {
  $ref?: string;
  type?: string;
  format?: string;
  enum?: unknown[];
  const?: unknown;
  items?: Schema;
  anyOf?: Schema[];
  allOf?: Schema[];
  oneOf?: Schema[];
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean | Schema;
  description?: string;
}
interface Operation {
  operationId: string;
  summary?: string;
  description?: string;
  tags?: string[];
  security?: unknown[];
  parameters?: {
    name: string;
    in: string;
    required?: boolean;
    schema: Schema;
    description?: string;
  }[];
  requestBody?: { content: Record<string, { schema: Schema }> };
  responses: Record<string, { content?: Record<string, { schema: Schema }> }>;
}
export interface Description {
  paths: Record<string, Record<string, Operation>>;
  components: { schemas: Record<string, Schema> };
}
export interface FieldLine {
  name: string;
  type: string;
  required: boolean;
  about: string | undefined;
}
export interface Endpoint {
  id: string;
  method: string;
  path: string;
  title: string;
  about: string | undefined;
  parameters: FieldLine[];
  body: FieldLine[];
  answer: FieldLine[];
  /** The answer is a list of these. */
  many: boolean;
}

const nameOf = (ref: string) => ref.split("/").at(-1) as string;
/** Two modules can have a thing of the same name. The module in front is ours to know. */
const shortName = (name: string) => name.split("__").at(-1) as string;

export function sayType(s: Schema): string {
  if (s.$ref) return shortName(nameOf(s.$ref));
  if (s.const !== undefined) return JSON.stringify(s.const);
  if (s.enum) return s.enum.map((v) => JSON.stringify(v)).join(" or ");
  const several = s.anyOf ?? s.oneOf ?? s.allOf;
  if (several) return [...new Set(several.map(sayType))].join(" or ");
  if (s.type === "array") return `list of ${s.items ? sayType(s.items) : "anything"}`;
  if (s.type === "string" && s.format) return s.format;
  if (s.type === "null") return "null";
  return s.type ?? "anything";
}

function fields(of: Description, schema: Schema | undefined): FieldLine[] {
  const s = schema?.$ref ? of.components.schemas[nameOf(schema.$ref)] : schema;
  return Object.entries(s?.properties ?? {}).map(([name, p]) => ({
    name,
    type: sayType(p),
    required: s?.required?.includes(name) ?? false,
    about: p.description,
  }));
}

/** What a key opens, by subject. */
export function endpoints(of: Description): Map<string, Endpoint[]> {
  const found = new Map<string, Endpoint[]>();
  for (const [path, methods] of Object.entries(of.paths)) {
    for (const [method, o] of Object.entries(methods)) {
      if (!o.security) continue;
      const answer = Object.entries(o.responses).find(([status]) => status.startsWith("2"))?.[1];
      const schema = answer?.content?.["application/json"]?.schema;
      const tag = o.tags?.[0] ?? "other";
      const list = found.get(tag) ?? [];
      list.push({
        id: o.operationId,
        method: method.toUpperCase(),
        path,
        title: o.summary ?? o.operationId,
        about: o.description,
        parameters: (o.parameters ?? [])
          .filter((p) => p.name !== "org_id" && p.in !== "cookie")
          .map((p) => ({
            name: p.name,
            type: `${sayType(p.schema)}, in the ${p.in}`,
            required: p.required ?? false,
            about: p.description,
          })),
        body: fields(of, o.requestBody?.content["application/json"]?.schema),
        answer: fields(of, schema?.items ?? schema),
        many: schema?.type === "array",
      });
      found.set(tag, list);
    }
  }
  return found;
}
