import pygame

# Always begin with initialization, sizing, and captioning
# Always begin with initialization, sizing, and captioning
pygame.init()
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
pygame.display.set_caption('Rectangle')
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
SHAPE_WIDTH = 200
SHAPE_HEIGHT = 150
BOARDER_THICKNESS = 100
SHAPE_FILL_COLOR = (255,0,200)
SHAPE_BOARDER_COLOR = (0,0,0)
BACKGROUND_COLOR = (255,128,128)


# A best practice is to do the drawing in its own function
def draw_scene():
    screen.fill(BACKGROUND_COLOR)  
    the_rectangle = (
        (SCREEN_WIDTH-SHAPE_WIDTH)//2,
        (SCREEN_HEIGHT-SHAPE_WIDTH)//2, 
        SHAPE_WIDTH,
        SHAPE_HEIGHT 
        )  # (x, y, width, height)
    pygame.draw.rect(screen, RED, the_rectangle)  # filled
    pygame.draw.rect(screen, BLACK, the_rectangle, BOARDER_THICKNESS)  # outlined
    pygame.display.flip()  # Put the drawing on the screen


# Draw the scene then wait for the QUIT event to come in
draw_scene()
while True:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            pygame.quit()
            raise SystemExit