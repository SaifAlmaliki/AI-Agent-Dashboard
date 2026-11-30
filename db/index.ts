import { drizzle } from 'drizzle-orm/postgres-js';
import postgres from 'postgres';
import * as schema from '@/db/schema';

function connect(url: string) {
  return drizzle({ client: postgres(url, { prepare: false }), schema });
}
type Db = ReturnType<typeof connect>;

let instance: Db | undefined;

// Created on first use, so first-run setup can write DATABASE_URL into .env.local
// and the running dev server picks it up without a restart.
function getDb(): Db {
  if (instance) return instance;
  const url = process.env.DATABASE_URL;
  if (!url) return connect('postgresql://placeholder-url'); // not cached: retried once it's set
  instance = connect(url);
  return instance;
}

export const db = new Proxy({} as Db, {
  get(_target, prop) {
    const real = getDb();
    const value = Reflect.get(real, prop, real);
    return typeof value === 'function' ? value.bind(real) : value;
  },
});
export * from '@/db/schema';
