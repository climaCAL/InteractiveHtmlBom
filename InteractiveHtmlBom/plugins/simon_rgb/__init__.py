def init(app):
    from .leds import init as leds_init
    leds_init(app)