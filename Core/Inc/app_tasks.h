#ifndef APP_TASKS_H
#define APP_TASKS_H

void App_SyncInit(void);
void App_TaskSensor_Run(void const *argument);
void App_TaskUI_Run(void const *argument);
void App_TaskComms_Run(void const *argument);

#endif /* APP_TASKS_H */
