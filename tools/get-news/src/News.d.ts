type Month =
  | '01'
  | '02'
  | '03'
  | '04'
  | '05'
  | '06'
  | '07'
  | '08'
  | '09'
  | '10'
  | '11'
  | '12';
type Day =
  | `${0}${1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9}`
  | `${1 | 2}${0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9}`
  | '30'
  | '31';

type DateString = `${number}/${Month}/${Day}`;

type DateTimeString = `${DateString} ${number}:${number}:${number}`;

export type NumberString = `${number}`;

declare global {
  interface NewsIndex {
    newsId: NumberString;
    top: number;
    time: DateString;
    attr: NumberString;
    attr_name: string;
    title: string;
    title_hint: string;
    title_color: string;
    unit: NumberString;
    unit_name: string;
    issuer: NumberString;
    name: string;
    clicks: NumberString;
    content_type: 'content';
    content: string;
    is_sync: number;
    d_confirm: number;
    permission: NumberString;
    news_image: string;
    news_image_width: number;
    news_image_height: number;
  }

  interface NewsContent {
    rcode: 200;
    uid: 'WID_6_2_74b34be63e44f7cb33f849179282b76ee71c1dad';
    newsId: NumberString;
    time: DateTimeString;
    attrId: string;
    title: string;
    unitId: NumberString;
    unit: string;
    issuer: string;
    content: string;
    content_type: 'content';
    resources: string;
    attachedfile: `${Array<[number, number, string]>}`;
    tags: string[];
    permission: NumberString;
    tag_show: number;
  }
}
