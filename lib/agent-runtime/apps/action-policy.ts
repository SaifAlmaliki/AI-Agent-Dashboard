const READ_VERBS = new Set(["GET", "LIST", "FETCH", "SEARCH", "FIND", "READ", "RETRIEVE", "QUERY", "COUNT", "CHECK", "LOOKUP", "DOWNLOAD", "VIEW", "DESCRIBE", "LOAD"]);

/** Words that mean a change even after a read verb, as in GET_OR_CREATE_FOLDER. */
const WRITE_WORDS = /(^|_)(CREATE|ADD|INSERT|UPDATE|UPSERT|SET|PATCH|EDIT|MODIFY|DELETE|REMOVE|TRASH|ARCHIVE|CLEAR|SEND|POST|REPLY|FORWARD|SHARE|INVITE|MOVE|RENAME|MERGE|CLOSE|APPROVE|ASSIGN|EXECUTE|RUN|TRIGGER|REVOKE|CANCEL|PUBLISH|UPLOAD|SUBSCRIBE|LIKE|UNLIKE|MARK)(_|$)/;

/**
 * Whether an action only reads, judged by its name. Anything unclear counts as a change, which only
 * means the user gets asked first. A wrong guess the other way could send mail on a web page's say-so.
 */
export function isReadOnlyAction(actionSlug: string, appSlug: string): boolean {
  const rest = actionSlug.toUpperCase().slice(appSlug.length + 1);
  // "Post" is also a noun: GET_POST_INSIGHTS and RETRIEVE_REDDIT_POST read one. Only right after the read verb, so
  // anything like GET_AND_POST still counts as a change.
  const verb = rest.split("_")[0];
  const named = READ_VERBS.has(verb) ? rest.replace(/^([A-Z]+_(?:(?!AND_|OR_)[A-Z]+_)?)POST(?=_|$)/, "$1ITEM") : rest;
  if (WRITE_WORDS.test(named)) return false;
  // A few name the thing first, as in YOUTUBE_VIDEO_DETAILS.
  return READ_VERBS.has(verb) || /_DETAILS$/.test(rest);
}
