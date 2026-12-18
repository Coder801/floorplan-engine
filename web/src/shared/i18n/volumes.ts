// Wording while prices are off (shared/prices.ts): laid over ru.ts, uk.ts and en.ts by index.ts,
// so the strings with prices stay where they are and come back with the switch. Only the strings
// that name a price, a sum or the estimate are here.

import type { Messages } from "./ru";

type Part<T> = { [K in keyof T]?: T[K] extends string ? string : Part<T[K]> };
type Volumes = Part<Messages>;

const ru: Volumes = {
  alpha: { points: {
    errors: "В чертежах, расчётах и объёмах работ возможны ошибки. Сверяйте размеры, сечения кабелей и количество, прежде чем начинать работы на объекте.",
    projects: "Ваши проекты сохраняются. После обновлений их пересобирают новым кодом — листы и объёмы работ могут немного измениться.",
  } },
  tour: { steps: {
    overview: { body: "Здесь коротко обо всём: комнаты и площади, сколько розеток и светильников запланировано. Количество работ и материалов — во вкладке «Объём работ»." },
    setup: { body: "Выберите, как вести кабель, делить автоматы в щите и что ещё нужно. Объём работ пересчитается под ваш выбор." },
  } },
  gate: { ownerNote: "Своя квартира или дом: один проект — чертежи, объём работ, вопросы. Можно позвать монтажника." },
  settings: { modes: { simpleNote: "чертёж, развёртки, трассы проводки, объём работ и вопросы — без инженерных подробностей" }, studioNote: "профиль, монтаж, команда и доступ" },
  legal: { terms: { sections: {
    service: { body: ["Shtroba разбирает загруженный дизайн-проект и готовит по нему чертежи электрики и сантехники, объём работ и вопросы о том, чего не хватает."] },
    drawing: { body: [
      "Чертежи и объём работ — справочные материалы. Перед работами их нужно сверить на месте.",
      "Монтаж выполняется по действующим нормам и под ответственность исполнителя работ.",
    ] },
  } } },
  studio: { sections: { prices: "Монтаж · электрика" } },
  download: { report: "Объём работ для печати" },
  report: {
    title: "Объём работ для печати",
    xlsxTitle: "Объём работ в Excel", xlsxLead: "Таблица с количеством по каждой позиции. Отметьте разделы.",
  },
  estimate: {
    includes: "Входит в работу", scopeNote: "Нажмите на работу, чтобы увидеть, что в неё входит.",
    tab: "Объём работ", totals: "Объём работ", none: "Объёмов нет: пересоберите проект (floorplan-engine build)",
  },
  overview: {
    compareNote: "Тот же набор, в котором другой ответ только на один вопрос настройки. Под числом — разница с вашим набором.",
  },
  rebuild: { title: "Пересчитываю проект…" },
  resetSetup: {
    goes: "Сбросятся: трасса кабелей, разводка, гофра и другие настройки монтажа, высота потолка из мастера, ответы по щиту — фазы, ввод, резерв, мастер-выключатель. Кабели, щит и объём работ посчитаются заново.",
  },
  wizard: {
    notice: { body: "Объём работ и щит посчитаны по допущениям. Не решено {{n}} из {{total}}: {{list}}" },
    required: "Обязательный шаг: влияет на объём работ",
    done: { totalLater: "Объёмы пересчитаются после применения." },
    steps: {
      conduit: {
        why: "По полу гофра обязательна всегда. Гофра защищает кабель и упрощает замену; гофра и укладка — в объёме работ.",
        options: { none: { note: "На потолке и в стенах — просто кабель, без гофры и её укладки." } },
      },
      loopConduit: { why: "У розетки в шлейфе два кабеля: приход и уход. Их можно вести в двух гофрах или в одной, но толще; гофра и клипсы — в объёме работ." },
      led: { why: "LED-лента работает от 12 В: нужен блок питания на каждый вывод подсветки. Блок и его монтаж — в объёме работ." },
      plaster: { options: { after: { note: "Кабель идёт в штробах: штробы в объёме работ." } } },
      rough: { options: { yes: { note: "В объёме работ на каждое помещение со светом: патрон, лампа, черновой выключатель и их монтаж." } } },
      labels: { options: { yes: { note: "Печать наклеек по виду «Маркировка» листа «Щит» и наклейка на каждый аппарат." } } },
      insulation: { options: { yes: { note: "Каждая силовая группа мегаомметром, протокол с сопротивлением изоляции: в объёме работ — по числу групп." } } },
      protection: { options: { yes: { note: "Каждое УЗО и дифавтомат и ток короткого замыкания на каждой силовой группе, протокол: в объёме работ — по числу групп." } } },
    },
  },
  work: {
    actions: { create: "Создать задачи из объёма работ" },
    approveAsk: "Утвердить план работ? После этого состав задач не меняется, новая работа — доп. задачей.",
    draftLead: "Черновик из объёма работ: поправьте задачи, потом отправьте заказчику.",
    approveLead: "Посмотрите задачи ниже. Каждую работу вы потом примете отдельно.",
    empty: {
      create: "Плана работ ещё нет. Задачи создаются из объёма работ последней сборки — до отправки заказчику их можно поправить.",
      noDraft: "В последней сборке нет объёма работ для задач — пересоберите проект.",
    },
    card: { mergeBlocked: { noTargets: "Некуда влить: у остальных задач состав уже согласован." } },
    form: { extraNote: "План утверждён: задача пойдёт как доп. работа — заказчик её согласует." },
  },
  prices: {
    title: "Монтаж · электрика", lead: "Как студия делает соединения: от этого зависит состав работ в проектах.",
    leave: "Есть несохранённые изменения. Уйти без сохранения?",
    saved: "Сохранено — учтётся при следующей сборке проектов",
    splice: {
      hint: "Меняет работу «соединение в подрозетнике» и примечание к объёму работ. Розеток шлейфа не касается: там перемычки через двойные клеммы. Учтётся при следующей сборке.",
    },
  },
};

const uk: Volumes = {
  alpha: { points: {
    errors: "У кресленнях, розрахунках і обсягах робіт можливі помилки. Звіряйте розміри, перерізи кабелів і кількість, перш ніж починати роботи на об’єкті.",
    projects: "Ваші проєкти зберігаються. Після оновлень їх перезбирають новим кодом — аркуші й обсяги робіт можуть трохи змінитися.",
  } },
  tour: { steps: {
    overview: { body: "Тут коротко про все: кімнати й площі, скільки розеток і світильників заплановано. Кількість робіт і матеріалів — у вкладці «Обсяг робіт»." },
    setup: { body: "Виберіть, як вести кабель, як розподілити автомати в щиті і що ще потрібно. Обсяг робіт перерахується під ваш вибір." },
  } },
  gate: { ownerNote: "Своя квартира чи будинок: один проєкт — креслення, обсяг робіт, питання. Можна покликати монтажника." },
  settings: { modes: { simpleNote: "креслення, розгортки, траси проводки, обсяг робіт і питання — без інженерних подробиць" }, studioNote: "профіль, монтаж, команда і доступ" },
  legal: { terms: { sections: {
    service: { body: ["Shtroba розбирає завантажений дизайн-проєкт і готує за ним креслення електрики й сантехніки, обсяг робіт і питання про те, чого бракує."] },
    drawing: { body: [
      "Креслення й обсяг робіт — довідкові матеріали. Перед роботами їх треба звірити на місці.",
      "Монтаж виконується за чинними нормами й під відповідальність виконавця робіт.",
    ] },
  } } },
  studio: { sections: { prices: "Монтаж · електрика" } },
  download: { report: "Обсяг робіт для друку" },
  report: {
    title: "Обсяг робіт для друку",
    xlsxTitle: "Обсяг робіт в Excel", xlsxLead: "Таблиця з кількістю за кожною позицією. Позначте розділи.",
  },
  estimate: {
    includes: "Входить у роботу", scopeNote: "Натисніть на роботу, щоб побачити, що до неї входить.",
    tab: "Обсяг робіт", totals: "Обсяг робіт", none: "Обсягів немає: перезберіть проєкт (floorplan-engine build)",
  },
  overview: {
    compareNote: "Той самий набір, у якому інша відповідь лише на одне питання налаштування. Під числом — різниця з вашим набором.",
  },
  rebuild: { title: "Перераховую проєкт…" },
  resetSetup: {
    goes: "Скинуться: траса кабелів, розведення, гофра та інші налаштування монтажу, висота стелі з майстра, відповіді щодо щита — фази, введення, резерв, майстер-вимикач. Кабелі, щит і обсяг робіт порахуються заново.",
  },
  wizard: {
    notice: { body: "Обсяг робіт і щит пораховано за припущеннями. Не вирішено {{n}} із {{total}}: {{list}}" },
    required: "Обов'язковий крок: впливає на обсяг робіт",
    done: { totalLater: "Обсяги перерахуються після застосування." },
    steps: {
      conduit: {
        why: "По підлозі гофра обов'язкова завжди. Гофра захищає кабель і спрощує заміну; гофра й укладання — в обсязі робіт.",
        options: { none: { note: "На стелі й у стінах — просто кабель, без гофри та її укладання." } },
      },
      loopConduit: { why: "У розетки в шлейфі два кабелі: прихід і вихід. Їх можна вести у двох гофрах або в одній, але товщій; гофра і кліпси — в обсязі робіт." },
      led: { why: "LED-стрічка працює від 12 В: потрібен блок живлення на кожен вивід підсвітки. Блок і його монтаж — в обсязі робіт." },
      plaster: { options: { after: { note: "Кабель іде в штробах: штроби в обсязі робіт." } } },
      rough: { options: { yes: { note: "В обсязі робіт на кожне приміщення зі світлом: патрон, лампа, чорновий вимикач і їхній монтаж." } } },
      labels: { options: { yes: { note: "Друк наліпок за видом «Маркування» аркуша «Щит» і наліпка на кожен апарат." } } },
      insulation: { options: { yes: { note: "Кожна силова група мегаомметром, протокол з опором ізоляції: в обсязі робіт — за кількістю груп." } } },
      protection: { options: { yes: { note: "Кожне ПЗВ і дифавтомат та струм короткого замикання на кожній силовій групі, протокол: в обсязі робіт — за кількістю груп." } } },
    },
  },
  work: {
    actions: { create: "Створити задачі з обсягу робіт" },
    approveAsk: "Затвердити план робіт? Після цього склад задач не змінюється, нова робота — додатковою задачею.",
    draftLead: "Чернетка з обсягу робіт: виправте задачі, потім надішліть замовнику.",
    approveLead: "Перегляньте задачі нижче. Кожну роботу ви потім приймете окремо.",
    empty: {
      create: "Плану робіт ще немає. Задачі створюються з обсягу робіт останньої збірки — до надсилання замовнику їх можна виправити.",
      noDraft: "В останній збірці немає обсягу робіт для задач — перезберіть проєкт.",
    },
    card: { mergeBlocked: { noTargets: "Нікуди влити: в інших задач склад уже погоджено." } },
    form: { extraNote: "План затверджено: задача піде як дод. робота — замовник її погодить." },
  },
  prices: {
    title: "Монтаж · електрика", lead: "Як студія робить з'єднання: від цього залежить склад робіт у проєктах.",
    leave: "Є незбережені зміни. Піти без збереження?",
    saved: "Збережено — врахується під час наступного збирання проєктів",
    splice: {
      hint: "Змінює роботу «з'єднання в підрозетнику» і примітку до обсягу робіт. Розеток шлейфу не стосується: там перемички через подвійні клеми. Врахується під час наступного збирання.",
    },
  },
};

const en: Volumes = {
  alpha: { points: {
    errors: "Drawings, calculations and quantities may contain errors. Check dimensions, cable sizes and quantities before starting work on site.",
    projects: "Your projects are kept. After updates they are rebuilt with the new code, so sheets and quantities may change slightly.",
  } },
  tour: { steps: {
    overview: { body: "Everything in brief: rooms and areas, how many sockets and lights are planned. The quantities of works and materials are on the “Scope of work” tab." },
    setup: { body: "Choose how the cable runs, how the breakers are split in the panel and what else you need. The scope of work is recalculated for your choice." },
  } },
  gate: { ownerNote: "Your own flat or house: one project — drawings, scope of work, questions. You can invite an installer." },
  settings: { modes: { simpleNote: "drawing, elevations, wiring routes, scope of work and questions — no engineering details" }, studioNote: "profile, mounting, team and access" },
  legal: { terms: { sections: {
    service: { body: ["Shtroba parses an uploaded design project and prepares drawings of the electrics and plumbing, the scope of work and questions about what is missing."] },
    drawing: { body: [
      "The drawings and the scope of work are reference material. Check them on site before the work.",
      "Installation is done by the current rules and under the responsibility of whoever does the work.",
    ] },
  } } },
  studio: { sections: { prices: "Mounting · electrical" } },
  download: { report: "Scope of work for print" },
  report: {
    title: "Scope of work for print",
    xlsxTitle: "Scope of work in Excel", xlsxLead: "A table with the quantity of each item. Tick the sections.",
  },
  estimate: {
    includes: "Included in the work", scopeNote: "Click a work item to see what it includes.",
    tab: "Scope of work", totals: "Scope of work", none: "No quantities: rebuild the project (floorplan-engine build)",
  },
  overview: {
    compareNote: "The same set with only one setup answer changed. Under the number is the difference from your set.",
  },
  rebuild: { title: "Recalculating the project…" },
  resetSetup: {
    goes: "What goes: the cable route, distribution, conduit and other mounting settings, the ceiling height set in the wizard, the panel answers — phases, input, backup, master switch. Cables, the panel and the scope of work are calculated anew.",
  },
  wizard: {
    notice: { body: "The scope of work and the panel rest on assumptions. Undecided, {{n}} of {{total}}: {{list}}" },
    required: "Required step: it changes the scope of work",
    done: { totalLater: "The quantities are recalculated once you apply." },
    steps: {
      conduit: {
        why: "On the floor conduit is always required. Conduit protects the cable and makes replacing it easier; conduit and laying are in the scope of work.",
        options: { none: { note: "On the ceiling and in the walls just the cable, with no conduit to lay." } },
      },
      loopConduit: { why: "A socket in a chain has two cables: in and out. They can go in two conduits or in one thicker one; conduit and clips are in the scope of work." },
      led: { why: "A LED strip runs on 12 V: each lighting output needs a power supply. The supply and fitting it are in the scope of work." },
      plaster: { options: { after: { note: "The cable runs in chases: chases are in the scope of work." } } },
      rough: { options: { yes: { note: "In the scope of work for each room with lights: a lamp holder, a bulb, a temporary switch and fitting them." } } },
      labels: { options: { yes: { note: "Stickers printed from the “Labels” view of the panel sheet, one on each device." } } },
      insulation: { options: { yes: { note: "Each power group with a megohmmeter, a report with the insulation resistance: in the scope of work by the number of groups." } } },
      protection: { options: { yes: { note: "Each RCD and RCBO and the short-circuit current on each power group, a report: in the scope of work by the number of groups." } } },
    },
  },
  work: {
    actions: { create: "Create tasks from the scope of work" },
    approveAsk: "Approve the work plan? After that the tasks are fixed, new work goes as an extra task.",
    draftLead: "A draft from the scope of work: adjust the tasks, then send it to the client.",
    approveLead: "Look through the tasks below. You will accept each work separately later.",
    empty: {
      create: "There is no work plan yet. Tasks are made from the scope of work of the latest build — you can adjust them before sending to the client.",
      noDraft: "The latest build has no scope of work for tasks — rebuild the project.",
    },
    card: { mergeBlocked: { noTargets: "Nowhere to merge: the other tasks are already agreed." } },
    form: { extraNote: "The plan is approved: the task goes as extra work, the client agrees to it." },
  },
  prices: {
    title: "Mounting · electrical", lead: "How the studio makes joints: the works in projects depend on it.",
    leave: "Some changes are not saved. Leave without saving?",
    saved: "Saved — taken into account at the next build of the projects",
    splice: {
      hint: "Changes the flush box joint work and the note to the scope of work. Looped sockets are not affected: they use jumpers through the double terminals. Taken into account at the next build.",
    },
  },
};

export const volumes = { ru, uk, en };
