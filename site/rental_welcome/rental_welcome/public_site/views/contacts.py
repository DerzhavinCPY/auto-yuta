"""Публичные контакты Auto-YUTA."""

CONTACTS = {
    "address": "г. Ижевск, ул. Ленина, 112",
    "phone": "+7 (341) 200-77-22",
    "phone_href": "+73412007722",
    "mobile_phone": "+7 900 200-77-22",
    "mobile_phone_href": "+79002007722",
    "email": "mano.3000@mail.ru",
    "map_url": "https://yandex.ru/maps/?ll=53.264967%2C56.848394&z=17&pt=53.264967%2C56.848394%2Cpm2rdm",
}


def get_contacts_context(context):
    context.no_cache = 1
    context.contacts_page = True
    context.title = "Контакты Auto-YUTA — прокат автомобилей в Ижевске"
    context.description = (
        "Связаться с Auto-YUTA: г. Ижевск, ул. Ленина, 112. "
        "Телефоны +7 (341) 200-77-22, +7 900 200-77-22. Почта mano.3000@mail.ru. Карта проезда."
    )
    context.contacts = dict(CONTACTS)
    return context
