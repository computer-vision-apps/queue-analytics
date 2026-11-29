export type Messages = Readonly<Record<string, string>>;

export interface LocaleBlock {
  readonly name: string;
  readonly dir: 'ltr' | 'rtl';
  readonly messages: Messages;
}

export interface ContentModel {
  readonly schemaVersion: 1;
  readonly app: 'queue-analytics';
  readonly defaultLocale: string;
  readonly locales: Readonly<Record<string, LocaleBlock>>;
}

export type MessageValues = Record<string, string | number | boolean | Date | null | undefined>;
export type Translate = (key: string, values?: MessageValues) => string;
