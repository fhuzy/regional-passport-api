from dataclasses import dataclass


@dataclass(frozen=True)
class Indicator:
    name: str
    unit: str = ""
    per_capita: bool = True
    change_unit: str = "%"
    ascending: bool = False


INDICATORS = {
    "population": Indicator("Численность населения", "чел.", per_capita=False),
    "grp_rub": Indicator("Валовой региональный продукт", "руб."),
    "grp_per_capita_rub": Indicator("ВРП на душу населения", "руб.", per_capita=False),
    "grp_real_growth": Indicator("Реальный прирост ВРП", "%", per_capita=False, change_unit="п. п."),
    "industrial_index": Indicator("Индекс промышленного производства", "%", per_capita=False, change_unit="п. п."),
    "inflation": Indicator("Инфляция (декабрь к декабрю)", "%", per_capita=False, change_unit="п. п.", ascending=True),
    "budget_revenue_rub": Indicator("Доходы консолидированного бюджета", "руб."),
    "budget_expenses_rub": Indicator("Расходы консолидированного бюджета", "руб."),
    "budget_balance_rub": Indicator("Профицит (+) / дефицит (−) консолидированного бюджета", "руб.", change_unit="руб."),
    "tax_nontax_rub": Indicator("Налоговые и неналоговые доходы бюджета субъекта", "руб."),
    "state_debt_rub": Indicator("Государственный долг субъекта", "руб."),
    "debt_load": Indicator("Долговая нагрузка", "%", per_capita=False, change_unit="п. п.", ascending=True),
    "federal_transfer_share": Indicator("Доля федеральных трансфертов в доходах консолидированного бюджета", "%", per_capita=False, change_unit="п. п."),
    "investment_rub": Indicator("Инвестиции в основной капитал", "руб."),
    "average_wage_rub": Indicator("Средняя начисленная зарплата", "руб./мес.", per_capita=False),
    "unemployment": Indicator("Уровень безработицы", "%", per_capita=False, change_unit="п. п.", ascending=True),
    "poverty": Indicator("Уровень бедности", "%", per_capita=False, change_unit="п. п.", ascending=True),
    "sme_count": Indicator("Количество субъектов МСП", "ед.", per_capita=False),
    "retail_turnover_rub": Indicator("Оборот розничной торговли", "руб."),
}


STRUCTURE_LABEL = "Отраслевая структура валовой добавленной стоимости"
STRUCTURE_SECTORS = {
    "grp_structure_a": "Сельское, лесное хозяйство, охота, рыболовство и рыбоводство",
    "grp_structure_b": "Добыча полезных ископаемых",
    "grp_structure_c": "Обрабатывающие производства",
    "grp_structure_d": "Электроэнергия, газ, пар и кондиционирование воздуха",
    "grp_structure_e": "Водоснабжение, водоотведение и обращение с отходами",
    "grp_structure_f": "Строительство",
    "grp_structure_g": "Оптовая и розничная торговля, ремонт автомобилей и мотоциклов",
    "grp_structure_h": "Транспортировка и хранение",
    "grp_structure_i": "Гостиницы и общественное питание",
    "grp_structure_j": "Информация и связь",
    "grp_structure_k": "Финансовая и страховая деятельность",
    "grp_structure_l": "Операции с недвижимым имуществом",
    "grp_structure_m": "Профессиональная, научная и техническая деятельность",
    "grp_structure_n": "Административная деятельность и сопутствующие услуги",
    "grp_structure_o": "Государственное управление, военная безопасность и социальное обеспечение",
    "grp_structure_p": "Образование",
    "grp_structure_q": "Здравоохранение и социальные услуги",
    "grp_structure_r": "Культура, спорт, досуг и развлечения",
    "grp_structure_s": "Предоставление прочих услуг",
    "grp_structure_t": "Домашние хозяйства как работодатели",
}
INDICATORS.update({
    code: Indicator(name, "%", per_capita=False, change_unit="п. п.")
    for code, name in STRUCTURE_SECTORS.items()
})
