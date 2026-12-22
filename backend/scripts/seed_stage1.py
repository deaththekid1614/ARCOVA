from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.config import settings
from app.db.session import SessionLocal
from app.models import (
    Answer,
    Assessment,
    AssessmentAttempt,
    ClassGroup,
    Course,
    DocumentExtraction,
    Enrollment,
    GenerationAttempt,
    GenerationJob,
    GenerationJobEvent,
    Institution,
    InstitutionMembership,
    LearningEvent,
    Lesson,
    LessonProgress,
    LessonScene,
    Module,
    PublicationReview,
    Question,
    Role,
    SourceDocument,
    SourceReference,
    TeacherAssignment,
    User,
    UserRole,
)

SEED_INST_A_CODE = "ARCOVA-SEED-A"
SEED_INST_B_CODE = "ARCOVA-SEED-B"
SEED_COURSE_TITLES = ["Intro to Data Science", "Unpublished Draft Course"]

TEACHER1_EMAIL = "teacher1@arcova.edu"
TEACHER2_EMAIL = "teacher2@arcova.edu"
STUDENT1_EMAIL = "student1@arcova.edu"
STUDENT2_EMAIL = "student2@arcova.edu"
DEFAULT_PASSWORD = "ArcovaPass123!"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_role(db: Session, name: str, description: str) -> Role:
    role = db.scalars(select(Role).where(Role.name == name)).first()
    if role is None:
        role = Role(name=name, description=description)
        db.add(role)
        db.flush()
    return role


def _ensure_main_institution(db: Session) -> Institution:
    main = db.scalars(
        select(Institution).where(Institution.code == settings.MAIN_INSTITUTION_CODE)
    ).first()
    if main is None:
        main = Institution(
            name=settings.MAIN_INSTITUTION_NAME,
            code=settings.MAIN_INSTITUTION_CODE,
        )
        db.add(main)
        db.flush()
    return main


def clear_previous_seed(db: Session) -> None:
    main_inst = _ensure_main_institution(db)

    seed_emails = [
        TEACHER1_EMAIL,
        TEACHER2_EMAIL,
        STUDENT1_EMAIL,
        STUDENT2_EMAIL,
        "teacher1@arcova.test",
        "teacher2@arcova.test",
        "student1@arcova.test",
        "student2@arcova.test",
    ]
    seed_users = list(db.scalars(select(User).where(User.email.in_(seed_emails))).all())
    seed_user_ids = [u.id for u in seed_users]

    seed_institutions = list(
        db.scalars(
            select(Institution).where(
                Institution.code.in_([SEED_INST_A_CODE, SEED_INST_B_CODE])
            )
        ).all()
    )
    seed_inst_ids = [i.id for i in seed_institutions]

    # Protect all user-uploaded content by moving it out of seed institutions to ARCOVA-MAIN
    if seed_inst_ids:
        db.execute(
            update(SourceDocument)
            .where(SourceDocument.institution_id.in_(seed_inst_ids))
            .values(institution_id=main_inst.id)
        )
        db.execute(
            update(GenerationJob)
            .where(GenerationJob.institution_id.in_(seed_inst_ids))
            .values(institution_id=main_inst.id)
        )
        db.execute(
            update(Course)
            .where(
                Course.institution_id.in_(seed_inst_ids),
                Course.title.notin_(SEED_COURSE_TITLES),
            )
            .values(institution_id=main_inst.id)
        )
        db.flush()

    seed_courses = []
    if seed_inst_ids:
        seed_courses = list(
            db.scalars(
                select(Course).where(
                    Course.institution_id.in_(seed_inst_ids),
                    Course.title.in_(SEED_COURSE_TITLES),
                )
            ).all()
        )
    seed_course_ids = [c.id for c in seed_courses]

    if seed_user_ids:
        db.execute(delete(Answer).where(Answer.student_id.in_(seed_user_ids)))
        db.execute(delete(AssessmentAttempt).where(AssessmentAttempt.student_id.in_(seed_user_ids)))
        db.execute(delete(LearningEvent).where(LearningEvent.student_id.in_(seed_user_ids)))
        db.execute(delete(LessonProgress).where(LessonProgress.student_id.in_(seed_user_ids)))
        db.execute(delete(Enrollment).where(Enrollment.student_id.in_(seed_user_ids)))
        db.execute(delete(TeacherAssignment).where(TeacherAssignment.teacher_id.in_(seed_user_ids)))

    if seed_course_ids:
        lesson_ids = list(
            db.scalars(select(Lesson.id).where(Lesson.course_id.in_(seed_course_ids))).all()
        )
        assessment_ids = list(
            db.scalars(
                select(Assessment.id).where(Assessment.course_id.in_(seed_course_ids))
            ).all()
        )
        if assessment_ids:
            attempt_ids = list(
                db.scalars(
                    select(AssessmentAttempt.id).where(
                        AssessmentAttempt.assessment_id.in_(assessment_ids)
                    )
                ).all()
            )
            if attempt_ids:
                db.execute(delete(Answer).where(Answer.attempt_id.in_(attempt_ids)))
                db.execute(
                    delete(AssessmentAttempt).where(AssessmentAttempt.id.in_(attempt_ids))
                )
            db.execute(delete(Question).where(Question.assessment_id.in_(assessment_ids)))
            db.execute(delete(Assessment).where(Assessment.id.in_(assessment_ids)))
        if lesson_ids:
            db.execute(delete(LessonScene).where(LessonScene.lesson_id.in_(lesson_ids)))
            db.execute(delete(Lesson).where(Lesson.id.in_(lesson_ids)))
        module_ids = list(
            db.scalars(select(Module.id).where(Module.course_id.in_(seed_course_ids))).all()
        )
        if module_ids:
            db.execute(delete(Module).where(Module.id.in_(module_ids)))
        db.execute(delete(Enrollment).where(Enrollment.course_id.in_(seed_course_ids)))
        db.execute(delete(TeacherAssignment).where(TeacherAssignment.course_id.in_(seed_course_ids)))
        db.execute(delete(Course).where(Course.id.in_(seed_course_ids)))

    if seed_inst_ids:
        db.execute(delete(ClassGroup).where(ClassGroup.institution_id.in_(seed_inst_ids)))
        db.execute(
            delete(InstitutionMembership).where(
                InstitutionMembership.institution_id.in_(seed_inst_ids)
            )
        )
        db.execute(delete(Institution).where(Institution.id.in_(seed_inst_ids)))

    if seed_user_ids:
        db.execute(delete(UserRole).where(UserRole.user_id.in_(seed_user_ids)))
        db.execute(delete(User).where(User.id.in_(seed_user_ids)))

    db.commit()


def run_seed() -> None:
    db = SessionLocal()
    try:
        clear_previous_seed(db)

        role_student = ensure_role(db, "student", "Student learner")
        role_teacher = ensure_role(db, "teacher", "Teacher / instructor")
        ensure_role(db, "institution_admin", "Institution administrator")
        ensure_role(db, "developer_operator", "ARCOVA internal operator")
        ensure_role(db, "platform_admin", "ARCOVA platform admin")
        ensure_role(db, "platform_owner", "ARCOVA platform owner")

        inst_a = Institution(name="Alpha Academy", code=SEED_INST_A_CODE)
        inst_b = Institution(name="Beta Institute", code=SEED_INST_B_CODE)
        db.add_all([inst_a, inst_b])
        db.flush()

        class_a = ClassGroup(
            institution_id=inst_a.id,
            name="Data Science Cohort A",
            code="DS-A",
        )
        db.add(class_a)
        db.flush()

        pwd_hash = hash_password(DEFAULT_PASSWORD)

        teacher1 = User(
            email=TEACHER1_EMAIL,
            password_hash=pwd_hash,
            full_name="Teacher One (Alpha)",
            institution_identifier="T-1001",
            is_active=True,
        )
        teacher2 = User(
            email=TEACHER2_EMAIL,
            password_hash=pwd_hash,
            full_name="Teacher Two (Unrelated)",
            institution_identifier="T-2001",
            is_active=True,
        )
        student1 = User(
            email=STUDENT1_EMAIL,
            password_hash=pwd_hash,
            full_name="Student One (Alpha)",
            institution_identifier="S-1001",
            is_active=True,
        )
        student2 = User(
            email=STUDENT2_EMAIL,
            password_hash=pwd_hash,
            full_name="Student Two (Alpha)",
            institution_identifier="S-1002",
            is_active=True,
        )
        db.add_all([teacher1, teacher2, student1, student2])
        db.flush()

        db.add_all(
            [
                UserRole(user_id=teacher1.id, role_id=role_teacher.id),
                UserRole(user_id=teacher2.id, role_id=role_teacher.id),
                UserRole(user_id=student1.id, role_id=role_student.id),
                UserRole(user_id=student2.id, role_id=role_student.id),
            ]
        )

        db.add_all(
            [
                InstitutionMembership(user_id=teacher1.id, institution_id=inst_a.id, role_label="teacher"),
                InstitutionMembership(user_id=teacher2.id, institution_id=inst_b.id, role_label="teacher"),
                InstitutionMembership(user_id=student1.id, institution_id=inst_a.id, role_label="student"),
                InstitutionMembership(user_id=student2.id, institution_id=inst_a.id, role_label="student"),
            ]
        )
        db.flush()

        published_now = utcnow()
        course1 = Course(
            institution_id=inst_a.id,
            title="Intro to Data Science",
            description="Seed course for Stage 1 student-teacher vertical slice.",
            status="published",
            published_at=published_now,
        )
        db.add(course1)
        db.flush()

        module1 = Module(course_id=course1.id, title="Foundations Hall", sequence_index=1)
        db.add(module1)
        db.flush()

        lesson1 = Lesson(
            course_id=course1.id,
            module_id=module1.id,
            title="What is Data Science?",
            summary="Introduction lesson.",
            sequence_index=1,
            target_duration_ms=180000,
            audio_asset_key="audio/lesson_001/scene_001.wav",
            video_asset_key="video/lesson_001/scene_001.mp4",
            subtitle_asset_key="subtitles/lesson_001/scene_001.vtt",
        )
        lesson2 = Lesson(
            course_id=course1.id,
            module_id=module1.id,
            title="Data Science Lifecycle",
            summary="Second lesson.",
            sequence_index=2,
            target_duration_ms=180000,
            audio_asset_key="audio/lesson_002/scene_001.wav",
            video_asset_key="video/lesson_002/scene_001.mp4",
            subtitle_asset_key="subtitles/lesson_002/scene_001.vtt",
        )
        db.add_all([lesson1, lesson2])
        db.flush()

        assessment1 = Assessment(
            course_id=course1.id,
            lesson_id=lesson1.id,
            title="Foundations Check",
            max_score=100.0,
        )
        db.add(assessment1)
        db.flush()

        q1 = Question(
            assessment_id=assessment1.id,
            sequence_index=1,
            prompt="What does the first step of the data science lifecycle involve?",
            question_type="short_answer",
            correct_answer="problem",
            points=50.0,
        )
        q2 = Question(
            assessment_id=assessment1.id,
            sequence_index=2,
            prompt="Type 'python' to confirm tooling.",
            question_type="short_answer",
            correct_answer="python",
            points=50.0,
        )
        db.add_all([q1, q2])
        db.flush()

        course2 = Course(
            institution_id=inst_a.id,
            title="Unpublished Draft Course",
            description="Must not appear to students.",
            status="draft",
            published_at=None,
        )
        db.add(course2)
        db.flush()

        db.add(
            TeacherAssignment(
                teacher_id=teacher1.id,
                institution_id=inst_a.id,
                course_id=course1.id,
                class_id=class_a.id,
            )
        )
        db.add(
            Enrollment(
                student_id=student1.id,
                institution_id=inst_a.id,
                course_id=course1.id,
                class_id=class_a.id,
                status="active",
            )
        )
        db.add(
            Enrollment(
                student_id=student2.id,
                institution_id=inst_a.id,
                course_id=course1.id,
                class_id=class_a.id,
                status="active",
            )
        )

        db.commit()

        print("STAGE 1 SEED COMPLETE")
        print(f"Password for all seed users: {DEFAULT_PASSWORD}")
        print(f"teacher1: {TEACHER1_EMAIL} (assigned to Intro to Data Science)")
        print(f"teacher2: {TEACHER2_EMAIL} (unrelated boundary-test teacher)")
        print(f"student1: {STUDENT1_EMAIL} (enrolled in Intro to Data Science)")
        print(f"student2: {STUDENT2_EMAIL} (enrolled in Intro to Data Science)")
        print(f"course1_id: {course1.id}")
        print(f"lesson1_id: {lesson1.id}")
        print(f"assessment1_id: {assessment1.id}")
        print(f"q1_id: {q1.id} (correct: {q1.correct_answer})")
        print(f"q2_id: {q2.id} (correct: {q2.correct_answer})")
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()